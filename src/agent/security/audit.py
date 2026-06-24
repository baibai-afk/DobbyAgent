from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.security.redact import redact_text


def audit_path() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "audit" / "events.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _args_digest(arguments: Any) -> str:
    try:
        payload = json.dumps(arguments, sort_keys=True, ensure_ascii=False, default=str)
    except TypeError:
        payload = str(arguments)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def log_audit_event(
    event: str,
    *,
    session_id: str | None = None,
    run_id: str | None = None,
    tool: str | None = None,
    success: bool | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    settings = get_settings()
    if not settings.audit_enabled:
        return
    path = audit_path()
    if settings.audit_max_file_mb > 0 and path.is_file():
        if path.stat().st_size > settings.audit_max_file_mb * 1_048_576:
            return
    record: dict[str, Any] = {
        "timestamp": time.time(),
        "operator_role": settings.operator_role,
        "session_id": session_id,
        "run_id": run_id,
        "event": event,
        "tool": tool,
        "success": success,
        "metadata": metadata or {},
    }
    line = redact_text(json.dumps(record, ensure_ascii=False))
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def log_tool_call(
    *,
    tool: str,
    arguments: Any,
    session_id: str | None,
    run_id: str | None = None,
) -> None:
    settings = get_settings()
    meta: dict[str, Any] = {"args_hash": _args_digest(arguments)}
    if settings.audit_include_tool_args:
        meta["args"] = arguments
    log_audit_event(
        "tool_call",
        session_id=session_id,
        run_id=run_id,
        tool=tool,
        metadata=meta,
    )


def log_tool_result(
    *,
    tool: str,
    success: bool,
    session_id: str | None,
    run_id: str | None = None,
    blocked: bool = False,
) -> None:
    log_audit_event(
        "tool_result",
        session_id=session_id,
        run_id=run_id,
        tool=tool,
        success=success,
        metadata={"blocked": blocked},
    )


def log_approval_decision(
    *,
    tool: str,
    approved: bool,
    session_id: str | None,
    run_id: str | None = None,
) -> None:
    log_audit_event(
        "approval_decision",
        session_id=session_id,
        run_id=run_id,
        tool=tool,
        success=approved,
        metadata={"approved": approved},
    )


def log_operator_denied(*, tool: str, session_id: str | None, run_id: str | None = None) -> None:
    log_audit_event(
        "operator_denied",
        session_id=session_id,
        run_id=run_id,
        tool=tool,
        success=False,
    )


def log_guardrail_block(*, layer: str, reason: str, session_id: str | None) -> None:
    log_audit_event(
        "guardrail_block",
        session_id=session_id,
        success=False,
        metadata={"layer": layer, "reason": reason},
    )


def log_session_start(*, session_id: str | None, goal: str, run_id: str | None = None) -> None:
    log_audit_event(
        "session_start",
        session_id=session_id,
        run_id=run_id,
        metadata={"goal_preview": goal[:200]},
    )


def log_goal_transition(
    *,
    session_id: str,
    transition: str,
    extra: dict[str, Any] | None = None,
) -> None:
    log_audit_event(
        "goal_transition",
        session_id=session_id,
        metadata={"transition": transition, **(extra or {})},
    )


def read_audit_events(
    *,
    limit: int = 50,
    event_type: str | None = None,
) -> list[dict[str, Any]]:
    path = audit_path()
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    events: list[dict[str, Any]] = []
    for line in reversed(lines):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event_type and item.get("event") != event_type:
            continue
        events.append(item)
        if len(events) >= limit:
            break
    return list(reversed(events))
