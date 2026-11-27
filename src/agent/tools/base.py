from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass
class ToolResult:
    success: bool
    output: str
    pending: bool = False


class Tool(ABC):
    name: str
    description: str

    @abstractmethod
    def parameters_schema(self) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def run(self, **kwargs: Any) -> ToolResult:
        raise NotImplementedError

    def to_openai_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters_schema(),
            },
        }


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}
        self._schemas_cache: list[dict[str, Any]] | None = None

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool
        self._schemas_cache = None

    def remove_tools(self, names: set[str]) -> None:
        for name in names:
            self._tools.pop(name, None)
        self._schemas_cache = None

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def list_tools(self) -> list[Tool]:
        return list(self._tools.values())

    def openai_schemas(self, names: frozenset[str] | None = None) -> list[dict[str, Any]]:
        if names is None:
            if self._schemas_cache is None:
                self._schemas_cache = [tool.to_openai_schema() for tool in self._tools.values()]
            return self._schemas_cache
        return [
            tool.to_openai_schema()
            for tool in self._tools.values()
            if tool.name in names
        ]

    def execute(
        self,
        name: str,
        arguments: dict[str, Any] | str,
        *,
        memory: Any = None,
    ) -> ToolResult:
        tool = self.get(name)
        if tool is None:
            return ToolResult(success=False, output=f"Unknown tool: {name}")

        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments) if arguments.strip() else {}
            except json.JSONDecodeError:
                return ToolResult(success=False, output=f"Invalid JSON arguments: {arguments}")

        from agent.config import get_settings

        settings = get_settings()
        if settings.tool_schema_validation:
            from agent.tools.validation import validate_tool_arguments

            error = validate_tool_arguments(tool.parameters_schema(), arguments)
            if error is not None:
                return ToolResult(success=False, output=f"Schema validation: {error}")

        try:
            kwargs = dict(arguments)
            if memory is not None:
                kwargs["memory"] = memory
            return tool.run(**kwargs)
        except TypeError as exc:
            return ToolResult(success=False, output=f"Invalid arguments for {name}: {exc}")
        except Exception as exc:  # noqa: BLE001 - surfaced to caller
            return ToolResult(success=False, output=f"Tool {name} failed: {exc}")


def reset_default_registry() -> None:
    """No-op; kept for plugin install/enable call sites."""
