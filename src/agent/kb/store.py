from __future__ import annotations

import hashlib
import re
import shutil
import time
from pathlib import Path

from agent.config import get_settings
from agent.rag.index import delete_indexed_document, index_file

_COLLECTION_RE = re.compile(r"^[a-zA-Z0-9_-]+$")


def kb_root() -> Path:
    root = get_settings().resolve_workspace() / ".agent" / "kb"
    root.mkdir(parents=True, exist_ok=True)
    return root


def normalize_collection(name: str) -> str:
    cleaned = name.strip()
    if not cleaned or not _COLLECTION_RE.match(cleaned):
        raise ValueError("Collection name must be alphanumeric with _ or -")
    return cleaned


def collection_dir(collection: str) -> Path:
    name = normalize_collection(collection)
    path = kb_root() / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def upload_to_collection(source: Path, collection: str | None = None) -> str:
    settings = get_settings()
    coll = normalize_collection(collection or settings.kb_default_collection)
    src = source.expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Not a file: {source}")

    dest_dir = collection_dir(coll)
    dest = dest_dir / src.name
    if dest.exists():
        stem = dest.stem
        suffix = dest.suffix
        counter = 1
        while dest.exists():
            dest = dest_dir / f"{stem}_{counter}{suffix}"
            counter += 1
    shutil.copy2(src, dest)

    workspace = settings.resolve_workspace().resolve()
    rel = str(dest.resolve().relative_to(workspace))
    index_file(rel, collection=coll)
    return rel


def list_kb_files(collection: str | None = None) -> list[Path]:
    root = kb_root()
    if collection:
        base = collection_dir(collection)
        if not base.exists():
            return []
        return [p for p in base.rglob("*") if p.is_file()]
    files: list[Path] = []
    for sub in root.iterdir():
        if sub.is_dir():
            files.extend(p for p in sub.rglob("*") if p.is_file())
    return files


def remove_kb_document(rel_path: str) -> bool:
    settings = get_settings()
    workspace = settings.resolve_workspace().resolve()
    target = (workspace / rel_path).resolve()
    try:
        target.relative_to(workspace)
    except ValueError as exc:
        raise PermissionError(f"Path outside workspace: {rel_path}") from exc
    delete_indexed_document(rel_path)
    if target.is_file():
        target.unlink()
        return True
    return False


def index_memory_file() -> str:
    from agent.cross_memory import memory_path

    mem_path = memory_path()
    if not mem_path.is_file():
        raise FileNotFoundError("No .agent/MEMORY.md file")
    settings = get_settings()
    workspace = settings.resolve_workspace().resolve()
    rel = str(mem_path.resolve().relative_to(workspace))
    index_file(rel, collection="memory")
    return rel
