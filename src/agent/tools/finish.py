from __future__ import annotations

from typing import Any

from agent.tools.base import Tool, ToolResult


class FinishTaskTool(Tool):
    name = "finish_task"
    description = (
        "Call this when the task is complete or cannot be completed. "
        "Provide a clear summary of what was done or what blocked progress."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "summary": {
                    "type": "string",
                    "description": "Final summary of the task outcome",
                },
            },
            "required": ["summary"],
        }

    def run(self, summary: str, **_: Any) -> ToolResult:
        return ToolResult(success=True, output=summary.strip())
