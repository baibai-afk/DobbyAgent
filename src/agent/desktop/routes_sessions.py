from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile

from agent.desktop.chat import create_draft_runtime, get_runtime, remove_runtime
from agent.desktop.schemas import (
    BrowserClickRequest,
    BrowserNavigateRequest,
    BrowserTypeRequest,
    SessionAttachRequest,
    SessionCreateRequest,
    SessionDetachRequest,
    SessionPatchRequest,
)
from agent.browser.errors import BrowserSessionError
from agent.browser.live import get_live_browser_state, user_click, user_navigate, user_type
from agent.security.url_guard import UrlGuardError
from agent.ingest.attach import attach_files, detach_attachment
from agent.session_store import (
    delete_session,
    get_session_detail,
    list_sessions,
    load_session,
    save_session,
    search_sessions,
    sync_session_state,
    update_session_title,
)

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


def _runtime_for_session(session_id: str):
    return get_runtime(session_id)


def _load_memory(session_id: str):
    memory = load_session(session_id)
    if memory is not None:
        return memory
    runtime = _runtime_for_session(session_id)
    if runtime is not None:
        return runtime.memory
    return None


@router.get("")
def api_list_sessions(limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    rows = list_sessions()
    start = max(0, offset)
    end = start + max(1, min(limit, 100))
    return rows[start:end]


# Must be declared before "/{session_id}", otherwise the path param swallows it.
@router.get("/search")
def api_search_sessions(q: str = "", limit: int = 20) -> list[dict[str, Any]]:
    """Search session titles and message text (powers the Cmd/Ctrl+K palette)."""
    return search_sessions(q, limit=limit)


@router.post("/draft")
def api_draft_session(body: SessionCreateRequest) -> dict[str, str]:
    title = body.title[:80] or "新建任务"
    runtime = create_draft_runtime(title=title)
    return {"session_id": runtime.memory.session_id or "", "title": title}


@router.post("")
def api_create_session(body: SessionCreateRequest) -> dict[str, str]:
    return api_draft_session(body)


@router.get("/{session_id}/sync")
def api_session_sync(session_id: str, after: int = 0) -> dict[str, Any]:
    payload = sync_session_state(session_id, after=max(0, after))
    if payload is None:
        raise HTTPException(status_code=404, detail="Session not found")
    runtime = get_runtime(session_id)
    if runtime is not None:
        payload["running"] = bool(runtime.running)
    return payload


@router.get("/{session_id}")
def api_session_detail(session_id: str) -> dict[str, Any]:
    detail = get_session_detail(session_id)
    if detail is None:
        runtime = get_runtime(session_id)
        if runtime is None:
            raise HTTPException(status_code=404, detail="Session not found")
        from agent.session_store import get_session_detail_from_memory

        detail = get_session_detail_from_memory(runtime.memory)
    runtime = get_runtime(session_id)
    detail["running"] = bool(runtime is not None and runtime.running)
    return detail


@router.patch("/{session_id}")
def api_patch_session(session_id: str, body: SessionPatchRequest) -> dict[str, str]:
    try:
        update_session_title(session_id, body.title)
    except ValueError as exc:
        msg = str(exc)
        code = 404 if "not found" in msg.lower() else 400
        raise HTTPException(status_code=code, detail=msg) from exc
    clean = body.title.strip()[:80]
    return {"session_id": session_id, "title": clean}


@router.post("/{session_id}/attach")
def api_attach_paths(session_id: str, body: SessionAttachRequest) -> dict[str, Any]:
    memory = _load_memory(session_id)
    if memory is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if not body.paths:
        raise HTTPException(status_code=400, detail="paths is required")
    try:
        attached = attach_files(memory, body.paths)
    except (FileNotFoundError, OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    save_session(memory, force=True)
    runtime = _runtime_for_session(session_id)
    if runtime is not None:
        runtime.memory = memory
    return {
        "count": len(attached),
        "attached": [item.to_dict() for item in attached],
        "attachments": [item.to_dict() for item in memory.attachments],
    }


@router.post("/{session_id}/attach-files")
async def api_attach_files(session_id: str, files: list[UploadFile] = File(...)) -> dict[str, Any]:
    memory = _load_memory(session_id)
    if memory is None:
        raise HTTPException(status_code=404, detail="Session not found")
    temp_paths: list[str] = []
    try:
        for upload in files:
            if not upload.filename:
                continue
            suffix = Path(upload.filename).suffix
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(await upload.read())
                temp_paths.append(tmp.name)
        if not temp_paths:
            raise HTTPException(status_code=400, detail="No files uploaded")
        attached = attach_files(memory, temp_paths)
    except (FileNotFoundError, OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        for path in temp_paths:
            Path(path).unlink(missing_ok=True)
    save_session(memory, force=True)
    runtime = _runtime_for_session(session_id)
    if runtime is not None:
        runtime.memory = memory
    return {
        "count": len(attached),
        "attached": [item.to_dict() for item in attached],
        "attachments": [item.to_dict() for item in memory.attachments],
    }


@router.delete("/{session_id}/attachments")
def api_detach_attachment(session_id: str, body: SessionDetachRequest) -> dict[str, Any]:
    memory = _load_memory(session_id)
    if memory is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if not body.path.strip():
        raise HTTPException(status_code=400, detail="path is required")
    removed = detach_attachment(memory, body.path)
    if not removed:
        raise HTTPException(status_code=404, detail="Attachment not found")
    save_session(memory, force=True)
    runtime = _runtime_for_session(session_id)
    if runtime is not None:
        runtime.memory = memory
    return {
        "ok": True,
        "attachments": [item.to_dict() for item in memory.attachments],
    }


@router.get("/{session_id}/browser")
def api_browser_state(session_id: str, refresh: bool = False) -> dict[str, Any]:
    memory = _load_memory(session_id)
    if memory is None:
        raise HTTPException(status_code=404, detail="Session not found")
    state = get_live_browser_state(session_id, memory=memory, force_screenshot=refresh)
    if state is None:
        return {"active": False, "session_id": memory.browser_session_id or session_id}
    return state


@router.post("/{session_id}/browser/navigate")
def api_browser_navigate(session_id: str, body: BrowserNavigateRequest) -> dict[str, Any]:
    memory = _load_memory(session_id)
    if memory is None:
        raise HTTPException(status_code=404, detail="Session not found")
    try:
        return user_navigate(session_id, body.url.strip(), memory=memory)
    except UrlGuardError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except BrowserSessionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{session_id}/browser/click")
def api_browser_click(session_id: str, body: BrowserClickRequest) -> dict[str, Any]:
    memory = _load_memory(session_id)
    if memory is None:
        raise HTTPException(status_code=404, detail="Session not found")
    try:
        return user_click(
            session_id,
            body.x,
            body.y,
            memory=memory,
            normalized=body.normalized,
        )
    except BrowserSessionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{session_id}/browser/type")
def api_browser_type(session_id: str, body: BrowserTypeRequest) -> dict[str, Any]:
    memory = _load_memory(session_id)
    if memory is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if not body.text.strip():
        raise HTTPException(status_code=400, detail="text is required")
    try:
        return user_type(
            session_id,
            body.text,
            selector=body.selector,
            memory=memory,
            clear=body.clear,
        )
    except BrowserSessionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{session_id}")
def api_delete_session(session_id: str) -> dict[str, bool]:
    if _load_memory(session_id) is None:
        raise HTTPException(status_code=404, detail="Session not found")
    delete_session(session_id)
    remove_runtime(session_id)
    return {"ok": True}
