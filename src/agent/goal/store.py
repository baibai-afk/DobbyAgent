from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.goal.models import SessionGoal


def _goals_dir() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "goals"
    path.mkdir(parents=True, exist_ok=True)
    return path


def goal_audit_path(session_id: str) -> Path:
    return _goals_dir() / f"{session_id}.jsonl"


def append_goal_audit(goal: SessionGoal, event: str, extra: dict[str, Any] | None = None) -> None:
    record = {
        "ts": time.time(),
        "event": event,
        "state": goal.state.value,
        "description": goal.description,
        "tokens_used": goal.tokens_used,
        "token_budget": goal.token_budget,
        **(extra or {}),
    }
    path = goal_audit_path(goal.session_id)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    settings = get_settings()
    if settings.audit_mirror_goal:
        from agent.security.audit import log_goal_transition

        log_goal_transition(
            session_id=goal.session_id,
            transition=event,
            extra=extra,
        )


def serialize_goal(goal: SessionGoal | None) -> str | None:
    if goal is None:
        return None
    return json.dumps(goal.to_dict(), ensure_ascii=False)


def deserialize_goal(data: str | None) -> SessionGoal | None:
    if not data:
        return None
    return SessionGoal.from_dict(json.loads(data))
