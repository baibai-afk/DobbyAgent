from __future__ import annotations

from typing import Any

from agent.reasoning.lessons import read_lessons, record_lesson
from agent.tools.base import Tool, ToolResult


class ReadLessonsTool(Tool):
    name = "read_lessons"
    description = "Read structured failure lessons from .agent/LESSONS.md."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "enum": ["ToolFailure", "GoalBlocked", "WrongApproach"],
                    "description": "Optional category filter",
                },
            },
        }

    def run(self, category: str | None = None, **_: Any) -> ToolResult:
        text = read_lessons(category=category)
        if not text:
            return ToolResult(success=True, output="(no lessons recorded)")
        return ToolResult(success=True, output=text)


class RecordLessonTool(Tool):
    name = "record_lesson"
    description = "Append a failure lesson to .agent/LESSONS.md (requires approval)."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "enum": ["ToolFailure", "GoalBlocked", "WrongApproach"],
                },
                "summary": {"type": "string"},
                "context": {"type": "string", "description": "Optional extra context"},
            },
            "required": ["category", "summary"],
        }

    def run(
        self,
        category: str,
        summary: str,
        context: str = "",
        **_: Any,
    ) -> ToolResult:
        record_lesson(category=category, summary=summary, context=context)
        return ToolResult(success=True, output=f"Recorded lesson under {category}.")
