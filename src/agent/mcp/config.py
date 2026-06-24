from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

TransportType = Literal["stdio", "streamable_http"]


class StdioServerConfig(BaseModel):
    enabled: bool = True
    transport: Literal["stdio"] = "stdio"
    command: str
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    require_approval: bool | None = None


class StreamableHttpServerConfig(BaseModel):
    enabled: bool = True
    transport: Literal["streamable_http"] = "streamable_http"
    url: str
    headers: dict[str, str] = Field(default_factory=dict)
    require_approval: bool | None = None


class MCPConfigFile(BaseModel):
    servers: dict[str, dict[str, Any]] = Field(default_factory=dict)

    def parsed_servers(self) -> dict[str, StdioServerConfig | StreamableHttpServerConfig]:
        result: dict[str, StdioServerConfig | StreamableHttpServerConfig] = {}
        for server_id, raw in self.servers.items():
            transport = raw.get("transport", "stdio")
            if transport == "stdio":
                result[server_id] = StdioServerConfig.model_validate(raw)
            elif transport in {"streamable_http", "http", "sse"}:
                payload = dict(raw)
                payload["transport"] = "streamable_http"
                result[server_id] = StreamableHttpServerConfig.model_validate(payload)
            else:
                raise ValueError(f"Unknown transport '{transport}' for server '{server_id}'")
        return result


def mcp_config_path() -> Path:
    from agent.config import get_settings

    return get_settings().resolve_workspace() / ".agent" / "mcp.json"


def default_mcp_config() -> dict[str, Any]:
    from agent.config import get_settings

    workspace = str(get_settings().resolve_workspace())
    return {
        "servers": {
            "filesystem": {
                "enabled": False,
                "transport": "stdio",
                "command": "npx",
                "args": ["-y", "@modelcontextprotocol/server-filesystem", workspace],
            }
        }
    }


def load_mcp_config() -> MCPConfigFile:
    path = mcp_config_path()
    if not path.is_file():
        return MCPConfigFile.model_validate(default_mcp_config())
    data = json.loads(path.read_text(encoding="utf-8"))
    return MCPConfigFile.model_validate(data)


def save_mcp_config(data: dict[str, Any]) -> MCPConfigFile:
    config = MCPConfigFile.model_validate(data)
    path = mcp_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return config


def mcp_tool_name(server_id: str, tool_name: str) -> str:
    safe_server = server_id.replace("__", "_")
    safe_tool = tool_name.replace("__", "_")
    return f"mcp_{safe_server}__{safe_tool}"


def parse_mcp_tool_name(agent_tool_name: str) -> tuple[str, str] | None:
    if not agent_tool_name.startswith("mcp_") or "__" not in agent_tool_name:
        return None
    rest = agent_tool_name[4:]
    server_id, _, tool_name = rest.partition("__")
    if not server_id or not tool_name:
        return None
    return server_id, tool_name
