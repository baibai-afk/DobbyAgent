from __future__ import annotations

from typing import Any, Callable

from agent.tools.base import Tool, ToolResult

_ask_user_handler: Callable[[str], str] | None = None


def set_ask_user_handler(handler: Callable[[str], str] | None) -> None:
    global _ask_user_handler
    _ask_user_handler = handler


class AskUserTool(Tool):
    name = "ask_user"
    description = (
        "Ask the user a clarifying question when you need more information to proceed."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "Question for the user"},
            },
            "required": ["question"],
        }

    def run(self, question: str, **_: Any) -> ToolResult:
        if _ask_user_handler is None:
            return ToolResult(
                success=False,
                output="No user interaction handler configured.",
                pending=True,
            )
        answer = _ask_user_handler(question)
        return ToolResult(success=True, output=answer)
