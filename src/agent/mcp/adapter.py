from __future__ import annotations

from typing import Any

from agent.mcp.config import parse_mcp_tool_name
from agent.mcp.manager import MCPToolInfo, get_mcp_manager
from agent.tools.base import Tool, ToolResult

MCP_DESCRIPTION_MAX_CHARS = 200


def _trim_schema(schema: dict[str, Any]) -> dict[str, Any]:
    trimmed = dict(schema)
    trimmed.pop("examples", None)
    props = trimmed.get("properties")
    if isinstance(props, dict):
        trimmed["properties"] = {
            key: {k: v for k, v in value.items() if k != "examples"}
            if isinstance(value, dict)
            else value
            for key, value in props.items()
        }
    return trimmed


class MCPToolAdapter(Tool):
    def __init__(self, info: MCPToolInfo) -> None:
        self._info = info
        self.name = info.agent_name
        desc = info.description or ""
        if len(desc) > MCP_DESCRIPTION_MAX_CHARS:
            desc = desc[: MCP_DESCRIPTION_MAX_CHARS - 3] + "..."
        self.description = f"[MCP:{info.server_id}] {desc}"

    @property
    def server_id(self) -> str:
        return self._info.server_id

    @property
    def mcp_tool_name(self) -> str:
        return self._info.name

    def parameters_schema(self) -> dict[str, Any]:
        schema = dict(self._info.input_schema or {})
        if "type" not in schema:
            schema["type"] = "object"
        if "properties" not in schema:
            schema["properties"] = {}
        return _trim_schema(schema)

    def run(self, **kwargs: Any) -> ToolResult:
        parsed = parse_mcp_tool_name(self.name)
        if parsed is None:
            return ToolResult(success=False, output=f"Invalid MCP tool name: {self.name}")
        server_id, _ = parsed
        manager = get_mcp_manager()
        try:
            output = manager.call_tool(server_id, self._info.name, kwargs)
            return ToolResult(success=True, output=output)
        except Exception as exc:  # noqa: BLE001 - surfaced to caller
            return ToolResult(success=False, output=f"MCP tool failed: {exc}")
