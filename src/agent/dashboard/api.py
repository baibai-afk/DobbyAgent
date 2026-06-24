from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles

from agent.config import get_settings
from agent.schedule.store import load_jobs, load_runs
from agent.security.audit import read_audit_events
from agent.session_store import get_session_detail, list_sessions
from agent.trace.store import (
    list_child_runs,
    list_runs,
    load_run,
    load_run_events,
    replay_run,
    tail_run_events,
)

security = HTTPBearer(auto_error=False)
_STATIC_DIR = Path(__file__).resolve().parent / "static"


def _require_api_key(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    key: str | None = Query(None, description="API key for EventSource (no Bearer header)"),
) -> None:
    settings = get_settings()
    expected = settings.dashboard_api_key
    if not expected:
        raise HTTPException(status_code=503, detail="DASHBOARD_API_KEY is not configured")
    token = (credentials.credentials if credentials else None) or key
    if token != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


def create_app() -> FastAPI:
    app = FastAPI(title="Agent Operations Dashboard", version="1.0.0")

    @app.get("/api/runs", dependencies=[Depends(_require_api_key)])
    def api_runs(limit: int = 50) -> list[dict[str, Any]]:
        return list_runs(limit=limit)

    @app.get("/api/runs/{run_id}", dependencies=[Depends(_require_api_key)])
    def api_run_detail(run_id: str) -> dict[str, Any]:
        meta = load_run(run_id)
        if meta is None:
            raise HTTPException(status_code=404, detail="Run not found")
        return {"meta": meta, "events": load_run_events(str(meta["run_id"]))}

    @app.get("/api/runs/{run_id}/children", dependencies=[Depends(_require_api_key)])
    def api_run_children(run_id: str) -> list[dict[str, Any]]:
        meta = load_run(run_id)
        if meta is None:
            raise HTTPException(status_code=404, detail="Run not found")
        return list_child_runs(str(meta["run_id"]))

    @app.get("/api/runs/{run_id}/replay", dependencies=[Depends(_require_api_key)])
    def api_run_replay(run_id: str, step: int | None = None) -> list[dict[str, Any]]:
        meta = load_run(run_id)
        if meta is None:
            raise HTTPException(status_code=404, detail="Run not found")
        return replay_run(str(meta["run_id"]), step=step)

    async def _sse_run_stream(run_id: str, after: int) -> Any:
        settings = get_settings()
        if not settings.dashboard_sse_enabled:
            yield f"event: error\ndata: {json.dumps({'detail': 'SSE disabled'})}\n\n"
            return

        poll_sec = max(0.05, settings.dashboard_sse_poll_ms / 1000.0)
        index = after
        while True:
            meta = load_run(run_id)
            if meta is None:
                yield f"event: error\ndata: {json.dumps({'detail': 'Run not found'})}\n\n"
                return

            resolved_id = str(meta["run_id"])
            events, index = tail_run_events(resolved_id, after_index=index)
            for event in events:
                payload = json.dumps(event, ensure_ascii=False)
                yield f"event: trace\ndata: {payload}\n\n"

            if meta.get("status") != "running":
                yield "event: done\ndata: {}\n\n"
                return

            await asyncio.sleep(poll_sec)

    @app.get("/api/runs/{run_id}/stream", dependencies=[Depends(_require_api_key)])
    async def api_run_stream(run_id: str, after: int = 0) -> StreamingResponse:
        meta = load_run(run_id)
        if meta is None:
            raise HTTPException(status_code=404, detail="Run not found")
        return StreamingResponse(
            _sse_run_stream(str(meta["run_id"]), after),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
        )

    @app.get("/api/sessions", dependencies=[Depends(_require_api_key)])
    def api_sessions() -> list[dict[str, Any]]:
        return list_sessions()

    @app.get("/api/sessions/{session_id}", dependencies=[Depends(_require_api_key)])
    def api_session_detail(session_id: str) -> dict[str, Any]:
        detail = get_session_detail(session_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Session not found")
        return detail

    @app.get("/api/audit", dependencies=[Depends(_require_api_key)])
    def api_audit(limit: int = 100, event: str | None = None) -> list[dict[str, Any]]:
        settings = get_settings()
        if not settings.audit_enabled:
            return []
        return read_audit_events(limit=limit, event_type=event or None)

    @app.get("/api/schedules", dependencies=[Depends(_require_api_key)])
    def api_schedules() -> list[dict[str, Any]]:
        return [job.to_dict() for job in load_jobs()]

    @app.get("/api/schedules/runs", dependencies=[Depends(_require_api_key)])
    def api_schedule_runs(job_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        return load_runs(job_id=job_id, limit=limit)

    if _STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

        @app.get("/")
        def index() -> FileResponse:
            return FileResponse(_STATIC_DIR / "index.html")

    return app


def serve() -> None:
    try:
        import uvicorn
    except ImportError as exc:
        raise RuntimeError(
            'uvicorn is required for dashboard serve. Install with: pip install -e ".[dashboard]"'
        ) from exc

    settings = get_settings()
    if not settings.dashboard_enabled:
        raise RuntimeError("Set DASHBOARD_ENABLED=true before starting the dashboard")
    if not settings.dashboard_api_key:
        raise RuntimeError("Set DASHBOARD_API_KEY before starting the dashboard")
    app = create_app()
    uvicorn.run(
        app,
        host=settings.dashboard_api_host,
        port=settings.dashboard_api_port,
        log_level="info",
    )
