from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.memory import AgentEvent, TaskMemory
from agent.security.redact import redact_text

_SKIP_EVENT_TYPES = frozenset({"thought_delta", "usage", "checkpoint"})


def runs_root() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "runs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def start_run_trace(
    *,
    session_id: str | None,
    goal: str,
    model: str,
    parent_run_id: str | None = None,
    role: str | None = None,
    depth: int | None = None,
    kind: str = "main",
) -> str:
    run_id = uuid.uuid4().hex[:12]
    run_dir = runs_root() / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    meta: dict[str, Any] = {
        "run_id": run_id,
        "session_id": session_id,
        "goal": goal,
        "model": model,
        "started_at": time.time(),
        "status": "running",
        "kind": kind,
    }
    if parent_run_id:
        meta["parent_run_id"] = parent_run_id
    if role:
        meta["role"] = role
    if depth is not None:
        meta["depth"] = depth
    (run_dir / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (run_dir / "events.jsonl").write_text("", encoding="utf-8")
    return run_id


def write_run_event(run_id: str, event: AgentEvent) -> None:
    if event.type in _SKIP_EVENT_TYPES:
        return
    run_dir = runs_root() / run_id
    if not run_dir.is_dir():
        return
    content = redact_text(event.content)
    line = json.dumps(
        {
            "type": event.type,
            "content": content,
            "metadata": event.metadata,
        },
        ensure_ascii=False,
    )
    with (run_dir / "events.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def finalize_run(run_id: str, mem: TaskMemory, *, status: str) -> None:
    run_dir = runs_root() / run_id
    meta_path = run_dir / "meta.json"
    if not meta_path.is_file():
        return
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["status"] = status
    meta["finished_at"] = time.time()
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    snapshot = {
        "message_count": len(mem.messages),
        "event_count": len(mem.events),
        "pending": mem.pending.kind if mem.pending else None,
        "resume_step": mem.resume_step,
    }
    (run_dir / "messages.snapshot.json").write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def infer_status(mem: TaskMemory) -> str:
    if mem.pending is not None:
        return "paused"
    if not mem.events:
        return "empty"
    last = mem.events[-1].type
    if last == "interrupted":
        return "interrupted"
    if last == "final":
        return "completed"
    if last in {"error", "step_limit"}:
        return last
    return "finished"


def list_runs(limit: int = 50) -> list[dict[str, Any]]:
    root = runs_root()
    runs: list[dict[str, Any]] = []
    for path in root.iterdir():
        if not path.is_dir():
            continue
        meta_path = path / "meta.json"
        if not meta_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        meta.setdefault("run_id", path.name)
        runs.append(meta)
    runs.sort(key=lambda item: float(item.get("started_at", 0)), reverse=True)
    return runs[:limit]


def list_child_runs(parent_run_id: str) -> list[dict[str, Any]]:
    parent = load_run(parent_run_id)
    if parent is None:
        return []
    parent_id = str(parent["run_id"])
    children = [
        run
        for run in list_runs(limit=500)
        if str(run.get("parent_run_id", "")) == parent_id
    ]
    children.sort(key=lambda item: float(item.get("started_at", 0)))
    return children


def tail_run_events(run_id: str, *, after_index: int = 0) -> tuple[list[dict[str, Any]], int]:
    events = load_run_events(run_id)
    new_events: list[dict[str, Any]] = []
    for index in range(after_index, len(events)):
        item = dict(events[index])
        item["step_index"] = index
        meta_step = item.get("metadata", {}).get("step")
        if meta_step is not None:
            item["step"] = meta_step
        new_events.append(item)
    return new_events, len(events)


def load_run(run_id: str) -> dict[str, Any] | None:
    run_dir = runs_root() / run_id
    meta_path = run_dir / "meta.json"
    if not meta_path.is_file():
        prefix = run_id.lower()
        for candidate in runs_root().iterdir():
            if candidate.is_dir() and candidate.name.startswith(prefix):
                meta_path = candidate / "meta.json"
                run_id = candidate.name
                break
    if not meta_path.is_file():
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["run_id"] = run_id
    return meta


def load_run_events(run_id: str) -> list[dict[str, Any]]:
    meta = load_run(run_id)
    if meta is None:
        return []
    run_dir = runs_root() / str(meta["run_id"])
    events_path = run_dir / "events.jsonl"
    if not events_path.is_file():
        return []
    events: list[dict[str, Any]] = []
    for line in events_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def replay_run(run_id: str, *, step: int | None = None) -> list[dict[str, Any]]:
    events = load_run_events(run_id)
    enriched: list[dict[str, Any]] = []
    for index, event in enumerate(events):
        item = dict(event)
        item["step_index"] = index
        meta_step = event.get("metadata", {}).get("step")
        if meta_step is not None:
            item["step"] = meta_step
        enriched.append(item)
    if step is None:
        return enriched
    return [
        event
        for event in enriched
        if event.get("step") is None or int(event["step"]) <= step
    ]
