from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from agent.config import get_settings
from agent.desktop.schemas import KbUploadRequest
from agent.kb.store import kb_root, remove_kb_document, upload_to_collection
from agent.rag.index import list_documents

router = APIRouter(prefix="/api/kb", tags=["kb"])

_KB_PREFIX = ".agent/kb/"


def _normalize_path(path: str) -> str:
    return path.replace("\\", "/")


def _is_kb_path(path: str) -> bool:
    return _normalize_path(path).startswith(_KB_PREFIX)


def _parse_collection_from_path(path: str) -> str:
    normalized = _normalize_path(path)
    parts = normalized.split("/")
    if len(parts) >= 3 and parts[0] == ".agent" and parts[1] == "kb":
        return parts[2]
    return "default"


def _public_doc(doc: dict[str, Any]) -> dict[str, Any]:
    path = _normalize_path(str(doc.get("path", "")))
    size_bytes: int | None = None
    try:
        full = get_settings().resolve_workspace() / path
        if full.is_file():
            size_bytes = full.stat().st_size
    except OSError:
        pass
    return {
        "path": path,
        "filename": Path(path).name,
        "collection": str(doc.get("collection") or _parse_collection_from_path(path)),
        "indexed_at": doc.get("indexed_at"),
        "mtime": doc.get("mtime"),
        "size_bytes": size_bytes,
        "stale": bool(doc.get("stale")),
    }


def _kb_documents(collection: str | None = None) -> list[dict[str, Any]]:
    docs = list_documents(collection=collection)
    kb_docs = [doc for doc in docs if _is_kb_path(str(doc.get("path", "")))]
    return [_public_doc(doc) for doc in kb_docs]


def _kb_collections() -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    for doc in _kb_documents():
        coll = str(doc["collection"])
        counts[coll] = counts.get(coll, 0) + 1

    root = kb_root()
    if root.exists():
        for sub in root.iterdir():
            if sub.is_dir():
                counts.setdefault(sub.name, 0)

    return [
        {"collection": name, "doc_count": count}
        for name, count in sorted(counts.items())
    ]


@router.get("/collections")
def api_kb_collections(scope: str = "kb") -> list[dict[str, Any]]:
    if scope == "kb":
        return _kb_collections()
    from agent.rag.index import list_collections

    return list_collections()


@router.get("/documents")
def api_kb_documents(collection: str | None = None, scope: str = "kb") -> list[dict[str, Any]]:
    if scope == "kb":
        docs = _kb_documents(collection=collection)
        if collection:
            docs = [d for d in docs if d["collection"] == collection]
        return docs
    from agent.rag.index import list_documents as all_documents

    return all_documents(collection=collection)


@router.post("/upload")
def api_kb_upload(body: KbUploadRequest) -> dict[str, Any]:
    uploaded: list[str] = []
    errors: list[str] = []
    for raw in body.paths:
        path = Path(raw.strip())
        if not path.is_file():
            errors.append(f"Not a file: {raw}")
            continue
        try:
            rel = upload_to_collection(path, collection=body.collection)
            uploaded.append(rel)
        except (FileNotFoundError, ValueError, OSError) as exc:
            errors.append(f"{raw}: {exc}")
    if not uploaded and errors:
        raise HTTPException(status_code=400, detail="; ".join(errors))
    return {"uploaded": uploaded, "errors": errors}


@router.post("/upload-files")
async def api_kb_upload_files(
    collection: str = Form("default"),
    files: list[UploadFile] = File(...),
) -> dict[str, Any]:
    uploaded: list[str] = []
    errors: list[str] = []
    for upload in files:
        if not upload.filename:
            errors.append("Empty filename")
            continue
        try:
            suffix = Path(upload.filename).suffix
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                content = await upload.read()
                tmp.write(content)
                tmp_path = Path(tmp.name)
            try:
                rel = upload_to_collection(tmp_path, collection=collection)
                uploaded.append(rel)
            finally:
                tmp_path.unlink(missing_ok=True)
        except (FileNotFoundError, ValueError, OSError) as exc:
            errors.append(f"{upload.filename}: {exc}")
    if not uploaded and errors:
        raise HTTPException(status_code=400, detail="; ".join(errors))
    return {"uploaded": uploaded, "errors": errors}


@router.delete("/documents")
def api_kb_remove(rel_path: str) -> dict[str, bool]:
    if not _is_kb_path(rel_path):
        raise HTTPException(status_code=400, detail="Only KB documents can be removed from this API")
    workspace = get_settings().resolve_workspace()
    try:
        (workspace / rel_path).resolve().relative_to(workspace)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Path outside workspace") from exc
    remove_kb_document(rel_path)
    return {"ok": True}
