from __future__ import annotations

import json
from typing import Any

from agent.config import get_settings
from agent.memory import TaskMemory
from agent.tools.base import Tool, ToolResult


class PostAgentMessageTool(Tool):
    name = "post_agent_message"
    description = (
        "Post a message to the session agent message bus for other subagents or the parent to read."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "topic": {
                    "type": "string",
                    "description": "Topic channel e.g. research, review, ops",
                },
                "content": {"type": "string", "description": "Message body"},
                "visibility": {
                    "type": "string",
                    "description": "broadcast (default) or parent_only",
                    "default": "broadcast",
                },
            },
            "required": ["topic", "content"],
        }

    def run(
        self,
        topic: str,
        content: str,
        visibility: str = "broadcast",
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.multi_agent_bus_enabled:
            return ToolResult(success=False, output="Agent message bus is disabled.")
        if memory is None or memory.message_bus is None:
            return ToolResult(success=False, output="No message bus on this session.")
        run_id = memory.current_subagent_run_id or "default"
        from_role = memory.subagent_role or ("parent" if memory.subagent_depth == 0 else "unknown")
        from_agent = memory.subagent_agent_id or "parent"
        message = memory.message_bus.post(
            run_id=run_id,
            from_role=from_role,
            from_agent=from_agent,
            topic=topic,
            content=content,
            visibility=visibility,
        )
        return ToolResult(success=True, output=f"Posted message {message.id} to topic '{message.topic}'.")


class ListAgentMessagesTool(Tool):
    name = "list_agent_messages"
    description = "List messages from the session agent message bus."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "run_id": {"type": "string", "description": "Filter by spawn batch run_id"},
                "topic": {"type": "string", "description": "Filter by topic"},
                "since_id": {"type": "string", "description": "Return messages after this id"},
                "limit": {"type": "integer", "default": 30},
            },
        }

    def run(
        self,
        run_id: str | None = None,
        topic: str | None = None,
        since_id: str | None = None,
        limit: int = 30,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.multi_agent_bus_enabled:
            return ToolResult(success=False, output="Agent message bus is disabled.")
        if memory is None or memory.message_bus is None:
            return ToolResult(success=False, output="No message bus on this session.")
        include_parent_only = memory.subagent_depth == 0
        effective_run_id = run_id or memory.current_subagent_run_id
        messages = memory.message_bus.list_messages(
            run_id=effective_run_id,
            topic=topic,
            since_id=since_id,
            limit=limit,
            include_parent_only=include_parent_only,
        )
        if not messages:
            return ToolResult(success=True, output="No messages.")
        payload = [msg.to_dict() for msg in messages]
        return ToolResult(success=True, output=json.dumps(payload, ensure_ascii=False, indent=2))
