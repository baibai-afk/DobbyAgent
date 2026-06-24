from __future__ import annotations

from typing import Any

from agent.goal.service import GoalService
from agent.memory import TaskMemory
from agent.tools.base import Tool, ToolResult


class UpdateGoalTool(Tool):
    name = "update_goal"
    description = (
        "Update the active session goal. Use status='complete' when the goal is fully achieved. "
        "Use status='progress' to record interim progress."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["complete", "progress"],
                    "description": "Goal status update",
                },
                "message": {
                    "type": "string",
                    "description": "Optional progress or completion note",
                },
            },
            "required": ["status"],
        }

    def run(
        self,
        status: str,
        message: str = "",
        *,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        if memory is None or memory.session_goal is None:
            return ToolResult(success=False, output="No active session goal.")
        service = GoalService(memory.session_goal)
        if status == "complete":
            service.mark_complete()
            note = message.strip()
            if note:
                memory.session_goal.progress_message = note
            return ToolResult(
                success=True,
                output=note or "Goal marked complete.",
            )
        if status == "progress":
            service.record_progress(message or "In progress")
            return ToolResult(success=True, output=memory.session_goal.progress_message or "Progress noted.")
        return ToolResult(success=False, output=f"Unknown status: {status}")
