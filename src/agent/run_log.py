"""Structured JSONL run log — answer "why was that run slow?" without SQLite.

Every mirrored event is one JSON line in ``<workspace>/.agent/logs/<session>.jsonl``
covering LLM timing (llm_ms, tokens, retries), tool calls (tool, duration,
success) and run milestones. Mirroring happens in ``TaskMemory.record_event``,
so anything visible in the timeline is also here, with the noisy types
(thought, transient heartbeats, compact tool output) filtered out.

Writing is fire-and-forget: a log failure must never disturb the run. Read it
back with :func:`read_log` (already formatted for a "last run diagnostics" view).
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Timeline types worth keeping on disk. Transient heartbeats (metadata
# "transient") and streaming chatter are excluded; tool_result contents are
# truncated so a big file write cannot bloat the log.
MIRRORED_TYPES = frozenset(
    {"usage", "tool_call", "tool_result", "final", "error", "interrupted", "status"}
)
_CONTENT_TRUNCATE = 400
# A single mirrored line beyond this size (fat tool_call args, huge tool
# results smuggled through metadata) is reduced to a stub with key names.
_LINE_MAX = 8192


def logs_dir(workspace: Path | None = None) -> Path:
    base = workspace or _current_workspace()
    return Path(base) / ".agent" / "logs"


def _current_workspace() -> Path:
    try:
        from agent.config import get_settings

        return get_settings().resolve_workspace()
    except Exception:  # noqa: BLE001 - logging must never break the caller
        return Path.cwd()


def _mirror_worthy(event: Any) -> bool:
    if getattr(event, "type", "") not in MIRRORED_TYPES:
        return False
    metadata = getattr(event, "metadata", {}) or {}
    if isinstance(metadata, dict) and metadata.get("transient"):
        return False
    return True


def record_event(session_id: str, event: Any, workspace: Path | None = None) -> None:
    """Append one mirrored event as a JSON line. Never raises."""
    if not session_id or not _mirror_worthy(event):
        return
    try:
        directory = logs_dir(workspace)
        directory.mkdir(parents=True, exist_ok=True)
        metadata = getattr(event, "metadata", {}) or {}
        if not isinstance(metadata, dict):
            metadata = {"raw": str(metadata)}
        payload = {
            "ts": time.time(),
            "type": getattr(event, "type", ""),
            "content": str(getattr(event, "content", "") or "")[:_CONTENT_TRUNCATE],
            "metadata": metadata,
        }
        line = json.dumps(payload, ensure_ascii=False, default=str)
        if len(line.encode("utf-8", errors="replace")) > _LINE_MAX:
            payload["metadata"] = {
                "truncated": True,
                "keys": sorted(metadata)[:20],
            }
            line = json.dumps(payload, ensure_ascii=False, default=str)
        with (directory / f"{session_id}.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except Exception:  # noqa: BLE001 - logging must never break the caller
        logger.debug("run log write failed", exc_info=True)


def read_log(session_id: str, *, tail: int = 200, workspace: Path | None = None) -> list[dict[str, Any]]:
    """Read back a session's mirrored events, newest last. Never raises."""
    try:
        path = logs_dir(workspace) / f"{session_id}.jsonl"
        if not path.is_file():
            return []
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        out: list[dict[str, Any]] = []
        for line in lines[-tail:]:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out
    except Exception:  # noqa: BLE001
        logger.debug("run log read failed", exc_info=True)
        return []


def summarize(session_id: str, *, tail: int = 500, workspace: Path | None = None) -> dict[str, Any]:
    """Aggregate the tail of a run: the numbers a diagnostics panel would show."""
    events = read_log(session_id, tail=tail, workspace=workspace)
    tools: dict[str, dict[str, Any]] = {}
    llm_ms = 0
    tokens = 0
    retries = 0
    errors = 0
    for event in events:
        kind = event.get("type", "")
        metadata = event.get("metadata", {}) or {}
        if kind == "usage":
            llm_ms += int(metadata.get("llm_ms", 0) or 0)
            tokens += int(metadata.get("total_tokens", 0) or 0)
        elif kind == "tool_result":
            name = str(metadata.get("tool") or "?")
            bucket = tools.setdefault(name, {"calls": 0, "failed": 0, "ms": 0})
            bucket["calls"] += 1
            bucket["ms"] += int(metadata.get("duration_ms", 0) or 0)
            if not metadata.get("success", True):
                bucket["failed"] += 1
        elif kind == "status" and metadata.get("phase") == "retry":
            retries += 1
        elif kind == "error":
            errors += 1
    slowest = sorted(tools.items(), key=lambda kv: kv[1]["ms"], reverse=True)[:5]
    return {
        "events": len(events),
        "llm_ms": llm_ms,
        "total_tokens": tokens,
        "retries": retries,
        "errors": errors,
        "tools": tools,
        "slowest_tools": [{"tool": name, **stats} for name, stats in slowest],
    }
