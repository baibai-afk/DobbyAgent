from __future__ import annotations

from pathlib import Path

from agent.config import get_settings
from agent.kb.store import remove_kb_document, upload_to_collection
from agent.rag.index import list_documents, sync_index


def format_doc_row(doc: dict) -> str:
    stale = " [stale]" if doc.get("stale") else ""
    coll = doc.get("collection", "workspace")
    return f"[{coll}] {doc['path']}{stale}"


def parse_kb_paths(text: str) -> list[str]:
    paths: list[str] = []
    for raw in text.replace("\n", " ").split():
        raw = raw.strip().strip('"').strip("'")
        if raw:
            paths.append(raw)
    return paths


def load_document_rows(collection: str | None = None) -> list[dict]:
    docs = list_documents(collection=collection or None)
    return sorted(docs, key=lambda item: (item.get("collection", ""), item.get("path", "")))


def upload_from_paths(paths: list[str], collection: str) -> tuple[int, str | None]:
    if not paths:
        return 0, "Enter at least one file path."
    settings = get_settings()
    coll = collection.strip() or settings.kb_default_collection
    uploaded = 0
    errors: list[str] = []
    for raw in paths:
        path = Path(raw).expanduser()
        try:
            upload_to_collection(path, collection=coll)
            uploaded += 1
        except (FileNotFoundError, ValueError, OSError) as exc:
            errors.append(f"{raw}: {exc}")
    if errors:
        return uploaded, "; ".join(errors)
    return uploaded, None


def run_kb_sync(collection: str | None = None) -> dict[str, int]:
    collections = [collection] if collection and collection.strip() else None
    return sync_index(collections=collections)


def remove_document(path: str) -> tuple[bool, str | None]:
    if not path.strip():
        return False, "Select a document first."
    try:
        remove_kb_document(path)
        return True, None
    except PermissionError as exc:
        return False, str(exc)
