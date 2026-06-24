from __future__ import annotations

import base64
import mimetypes
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

from agent.security.url_guard import UrlGuardError, validate_http_url
from agent.tools.file import MAX_FILE_BYTES, _resolve_safe_path

router = APIRouter(prefix="/api/workspace", tags=["workspace"])

TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".json",
    ".jsonl",
    ".yaml",
    ".yml",
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".html",
    ".htm",
    ".css",
    ".xml",
    ".csv",
    ".toml",
    ".ini",
    ".cfg",
    ".env",
    ".sh",
    ".bat",
    ".ps1",
    ".sql",
    ".rs",
    ".go",
    ".java",
    ".c",
    ".cpp",
    ".h",
    ".hpp",
    ".rb",
    ".php",
    ".swift",
    ".kt",
    ".log",
}

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico", ".bmp"}


def _is_text_file(path: Path) -> bool:
    if path.suffix.lower() in TEXT_EXTENSIONS:
        return True
    if not path.suffix:
        return True
    return False


def _preview_file(target: Path, rel_path: str) -> dict[str, object]:
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"File not found: {rel_path}")
    if not target.is_file():
        raise HTTPException(status_code=400, detail=f"Not a file: {rel_path}")

    stat = target.stat()
    size = stat.st_size
    modified_at = int(stat.st_mtime)
    filename = target.name
    ext = target.suffix.lower()

    if ext in IMAGE_EXTENSIONS:
        if size > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail=f"Image too large ({size} bytes)")
        raw = target.read_bytes()
        mime, _ = mimetypes.guess_type(str(target))
        mime = mime or "application/octet-stream"
        data_url = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
        return {
            "kind": "binary",
            "path": rel_path,
            "filename": filename,
            "size": size,
            "modified_at": modified_at,
            "mime": mime,
            "data_url": data_url,
            "truncated": False,
        }

    if not _is_text_file(target):
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported preview type: {ext or '(no extension)'}",
        )

    truncated = size > MAX_FILE_BYTES
    if truncated:
        content = target.read_bytes()[:MAX_FILE_BYTES].decode("utf-8", errors="replace")
    else:
        content = target.read_text(encoding="utf-8", errors="replace")

    return {
        "kind": "text",
        "path": rel_path,
        "filename": filename,
        "size": size,
        "modified_at": modified_at,
        "content": content,
        "truncated": truncated,
    }


@router.get("/preview")
def api_workspace_preview(
    path: str | None = Query(default=None),
    url: str | None = Query(default=None),
) -> dict[str, object]:
    if path and url:
        raise HTTPException(status_code=400, detail="Provide either path or url, not both")
    if not path and not url:
        raise HTTPException(status_code=400, detail="path or url is required")

    if url:
        try:
            validate_http_url(url.strip())
        except UrlGuardError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"kind": "url", "url": url.strip()}

    rel = path.strip().replace("\\", "/").lstrip("/")
    if not rel:
        raise HTTPException(status_code=400, detail="path is required")
    try:
        target = _resolve_safe_path(rel)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    return _preview_file(target, rel)
