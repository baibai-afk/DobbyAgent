"""Run-trace API: browse and replay what the agent actually did.

Traces are written by ``agent.trace.store`` into ``<workspace>/.agent/runs``.
These endpoints expose them to the desktop so a finished run can be replayed
event by event instead of reconstructed from chat history.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from agent.config import get_settings

router = APIRouter(prefix="/api/runs", tags=["runs"])


@router.get("")
def api_list_runs(limit: int = 50) -> dict[str, Any]:
    from agent.trace.store import list_runs

    settings = get_settings()
    if not settings.trace_enabled:
        return {"enabled": False, "runs": []}
    capped = max(1, min(int(limit or 50), 200))
    return {"enabled": True, "runs": list_runs(limit=capped)}


@router.get("/{run_id}")
def api_run_detail(run_id: str) -> dict[str, Any]:
    from agent.trace.store import list_child_runs, load_run, load_run_events

    meta = load_run(run_id)
    if meta is None:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    resolved = str(meta["run_id"])
    return {
        "meta": meta,
        "events": load_run_events(resolved),
        "children": list_child_runs(resolved),
    }
