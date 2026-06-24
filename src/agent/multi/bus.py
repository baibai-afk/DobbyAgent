from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from agent.config import get_settings


@dataclass
class AgentMessage:
    id: str
    run_id: str
    from_role: str
    from_agent: str
    topic: str
    content: str
    timestamp: float
    visibility: str = "broadcast"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _bus_persist_path(session_id: str | None) -> Path | None:
    settings = get_settings()
    if not settings.multi_agent_bus_persist:
        return None
    sid = session_id or "default"
    path = settings.resolve_workspace() / ".agent" / "multi" / "bus" / f"{sid}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


class AgentMessageBus:
    def __init__(self, *, session_id: str | None = None) -> None:
        self._session_id = session_id
        self._lock = threading.RLock()
        self._messages: list[AgentMessage] = []

    @classmethod
    def create(cls, *, session_id: str | None = None) -> AgentMessageBus:
        return cls(session_id=session_id)

    def post(
        self,
        *,
        run_id: str,
        from_role: str,
        from_agent: str,
        topic: str,
        content: str,
        visibility: str = "broadcast",
    ) -> AgentMessage:
        settings = get_settings()
        message = AgentMessage(
            id=uuid.uuid4().hex[:12],
            run_id=run_id,
            from_role=from_role,
            from_agent=from_agent,
            topic=topic.strip() or "general",
            content=content.strip(),
            timestamp=time.time(),
            visibility=visibility,
        )
        with self._lock:
            self._messages.append(message)
            max_messages = settings.multi_agent_bus_max_messages
            if len(self._messages) > max_messages:
                self._messages = self._messages[-max_messages:]
            self._persist(message)
        return message

    def list_messages(
        self,
        *,
        run_id: str | None = None,
        topic: str | None = None,
        since_id: str | None = None,
        limit: int = 50,
        include_parent_only: bool = False,
    ) -> list[AgentMessage]:
        with self._lock:
            items = list(self._messages)
        if since_id:
            ids = [m.id for m in items]
            if since_id in ids:
                items = items[ids.index(since_id) + 1 :]
        if run_id:
            items = [m for m in items if m.run_id == run_id]
        if topic:
            items = [m for m in items if m.topic == topic]
        if not include_parent_only:
            items = [m for m in items if m.visibility != "parent_only"]
        return items[-limit:]

    def snapshot_for_parent(self, run_id: str | None = None) -> str:
        messages = self.list_messages(run_id=run_id, limit=100, include_parent_only=True)
        if not messages:
            return "(no bus messages)"
        lines: list[str] = []
        for msg in messages:
            lines.append(
                f"[{msg.topic}] {msg.from_role}/{msg.from_agent}: {msg.content[:500]}"
            )
        return "\n".join(lines)

    def _persist(self, message: AgentMessage) -> None:
        path = _bus_persist_path(self._session_id)
        if path is None:
            return
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(message.to_dict(), ensure_ascii=False) + "\n")
