from __future__ import annotations
import logging


import asyncio
import json
import threading
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Any

from agent.config import get_settings
from agent.mcp.config import (
    MCPConfigFile,
    StreamableHttpServerConfig,
    StdioServerConfig,
    load_mcp_config,
    mcp_tool_name,
)

logger = logging.getLogger(__name__)


@dataclass
class MCPToolInfo:
    server_id: str
    name: str
    description: str
    input_schema: dict[str, Any]
    agent_name: str


@dataclass
class MCPServerStatus:
    server_id: str
    enabled: bool
    transport: str
    status: str
    tool_count: int = 0
    error: str | None = None


@dataclass
class _ServerSession:
    server_id: str
    stack: AsyncExitStack
    session: Any
    config: StdioServerConfig | StreamableHttpServerConfig


class MCPManager:
    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._sessions: dict[str, _ServerSession] = {}
        self._server_errors: dict[str, str] = {}
        self._tools_cache: list[MCPToolInfo] | None = None
        self._tools_cache_mtime: float | None = None
        self._lock = threading.Lock()

    def invalidate_tools_cache(self) -> None:
        self._tools_cache = None
        self._tools_cache_mtime = None

    def _ensure_loop(self) -> asyncio.AbstractEventLoop:
        if self._loop is not None:
            return self._loop

        ready = threading.Event()

        def run_loop() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self._loop = loop
            ready.set()
            loop.run_forever()

        self._thread = threading.Thread(target=run_loop, daemon=True, name="mcp-loop")
        self._thread.start()
        ready.wait(timeout=5)
        if self._loop is None:
            raise RuntimeError("Failed to start MCP event loop")
        return self._loop

    def _run(self, coro: Any) -> Any:
        loop = self._ensure_loop()
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        return future.result(timeout=120)

    async def _connect_stdio(self, server_id: str, config: StdioServerConfig) -> _ServerSession:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        params = StdioServerParameters(
            command=config.command,
            args=config.args,
            env=config.env or None,
        )
        stack = AsyncExitStack()
        read, write = await stack.enter_async_context(stdio_client(params))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        return _ServerSession(server_id=server_id, stack=stack, session=session, config=config)

    async def _connect_http(self, server_id: str, config: StreamableHttpServerConfig) -> _ServerSession:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client

        stack = AsyncExitStack()
        read, write, _ = await stack.enter_async_context(
            streamablehttp_client(config.url, headers=config.headers or None)
        )
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        return _ServerSession(server_id=server_id, stack=stack, session=session, config=config)

    async def _connect(self, server_id: str, config: StdioServerConfig | StreamableHttpServerConfig) -> _ServerSession:
        if isinstance(config, StdioServerConfig):
            return await self._connect_stdio(server_id, config)
        return await self._connect_http(server_id, config)

    async def _get_session(self, server_id: str, config: StdioServerConfig | StreamableHttpServerConfig) -> Any:
        if server_id in self._sessions:
            return self._sessions[server_id].session
        session_info = await self._connect(server_id, config)
        self._sessions[server_id] = session_info
        self._server_errors.pop(server_id, None)
        return session_info.session

    async def list_server_tools(
        self, server_id: str, config: StdioServerConfig | StreamableHttpServerConfig
    ) -> list[MCPToolInfo]:
        session = await self._get_session(server_id, config)
        response = await session.list_tools()
        tools: list[MCPToolInfo] = []
        for tool in response.tools:
            schema = tool.inputSchema if isinstance(tool.inputSchema, dict) else {}
            tools.append(
                MCPToolInfo(
                    server_id=server_id,
                    name=tool.name,
                    description=tool.description or tool.name,
                    input_schema=schema,
                    agent_name=mcp_tool_name(server_id, tool.name),
                )
            )
        return tools

    async def list_all_tools_async(self, config: MCPConfigFile | None = None) -> list[MCPToolInfo]:
        settings = get_settings()
        if not settings.mcp_enabled:
            return []
        cfg = config or load_mcp_config()
        all_tools: list[MCPToolInfo] = []
        for server_id, server_cfg in cfg.parsed_servers().items():
            if not server_cfg.enabled:
                continue
            try:
                tools = await self.list_server_tools(server_id, server_cfg)
                all_tools.extend(tools)
            except Exception as exc:  # noqa: BLE001 - intentional fallback
                self._server_errors[server_id] = str(exc)
        return all_tools

    def list_all_tools(self, config: MCPConfigFile | None = None) -> list[MCPToolInfo]:
        cfg = config or load_mcp_config()
        mtime = getattr(cfg, "mtime", None)
        if (
            self._tools_cache is not None
            and (mtime is None or mtime == self._tools_cache_mtime)
        ):
            return list(self._tools_cache)
        try:
            tools = self._run(self.list_all_tools_async(cfg))
        except Exception:  # noqa: BLE001 - intentional fallback
            tools = []
        self._tools_cache = list(tools)
        self._tools_cache_mtime = mtime
        return list(tools)

    def server_statuses(self) -> list[MCPServerStatus]:
        cfg = load_mcp_config()
        tools = self.list_all_tools(cfg)
        counts: dict[str, int] = {}
        for tool in tools:
            counts[tool.server_id] = counts.get(tool.server_id, 0) + 1

        statuses: list[MCPServerStatus] = []
        for server_id, server_cfg in cfg.parsed_servers().items():
            if not server_cfg.enabled:
                statuses.append(
                    MCPServerStatus(
                        server_id=server_id,
                        enabled=False,
                        transport=server_cfg.transport,
                        status="disabled",
                    )
                )
                continue
            if server_id in self._server_errors:
                statuses.append(
                    MCPServerStatus(
                        server_id=server_id,
                        enabled=True,
                        transport=server_cfg.transport,
                        status="error",
                        error=self._server_errors[server_id],
                    )
                )
                continue
            statuses.append(
                MCPServerStatus(
                    server_id=server_id,
                    enabled=True,
                    transport=server_cfg.transport,
                    status="ok",
                    tool_count=counts.get(server_id, 0),
                )
            )
        return statuses

    async def call_tool_async(
        self,
        server_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        config: MCPConfigFile | None = None,
    ) -> str:
        cfg = config or load_mcp_config()
        servers = cfg.parsed_servers()
        if server_id not in servers:
            raise ValueError(f"Unknown MCP server: {server_id}")
        server_cfg = servers[server_id]
        session = await self._get_session(server_id, server_cfg)
        result = await session.call_tool(tool_name, arguments)
        parts: list[str] = []
        for block in result.content:
            text = getattr(block, "text", None)
            if text:
                parts.append(text)
            else:
                parts.append(str(block))
        output = "\n".join(parts) if parts else json.dumps({"content": str(result.content)})
        max_chars = get_settings().tool_result_max_chars
        if len(output) > max_chars:
            output = output[:max_chars] + f"\n...(truncated, {len(output)} chars total)"
        return output

    def call_tool(self, server_id: str, tool_name: str, arguments: dict[str, Any]) -> str:
        return self._run(self.call_tool_async(server_id, tool_name, arguments))

    async def test_server_async(self, server_id: str) -> dict[str, Any]:
        cfg = load_mcp_config()
        servers = cfg.parsed_servers()
        if server_id not in servers:
            raise ValueError(f"Unknown MCP server: {server_id}")
        server_cfg = servers[server_id]
        tools = await self.list_server_tools(server_id, server_cfg)
        return {
            "server_id": server_id,
            "status": "ok",
            "tools": [{"name": t.agent_name, "description": t.description} for t in tools],
        }

    def test_server(self, server_id: str) -> dict[str, Any]:
        return self._run(self.test_server_async(server_id))

    def close_all(self) -> None:
        if self._loop is None:
            return

        async def _close() -> None:
            for info in list(self._sessions.values()):
                await info.stack.aclose()
            self._sessions.clear()

        try:
            self._run(_close())
        except Exception:
            logger.debug("close_all suppressed exception", exc_info=True)
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)


_manager: MCPManager | None = None


def get_mcp_manager() -> MCPManager:
    global _manager
    if _manager is None:
        _manager = MCPManager()
    return _manager


def reset_mcp_manager() -> None:
    global _manager
    if _manager is not None:
        _manager.close_all()
    _manager = None
