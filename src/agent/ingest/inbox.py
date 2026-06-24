from __future__ import annotations

import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from agent.config import get_settings

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tiff"}
AUDIO_SUFFIXES = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}
DOCUMENT_SUFFIXES = {".pdf", ".docx", ".xlsx", ".xls", ".html", ".htm", ".md", ".txt", ".csv"}


@dataclass
class Attachment:
    path: str
    kind: str
    original_name: str
    ingested_at: float

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "kind": self.kind,
            "original_name": self.original_name,
            "ingested_at": self.ingested_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Attachment:
        return cls(
            path=str(data["path"]),
            kind=str(data.get("kind", "other")),
            original_name=str(data.get("original_name", data["path"])),
            ingested_at=float(data.get("ingested_at", time.time())),
        )


def infer_kind(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        return "image"
    if suffix in AUDIO_SUFFIXES:
        return "audio"
    if suffix in VIDEO_SUFFIXES:
        return "video"
    if suffix in DOCUMENT_SUFFIXES:
        return "document"
    return "other"


def inbox_dir(session_id: str | None = None) -> Path:
    settings = get_settings()
    sid = session_id or "shared"
    path = settings.resolve_workspace() / ".agent" / "inbox" / sid
    path.mkdir(parents=True, exist_ok=True)
    return path


def _max_bytes() -> int:
    return get_settings().ingest_max_file_mb * 1024 * 1024


def copy_to_inbox(source: Path, session_id: str | None = None) -> Attachment:
    settings = get_settings()
    if not settings.ingest_enabled:
        raise ValueError("Ingest is disabled. Set INGEST_ENABLED=true")

    source = source.resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Not a file: {source}")

    size = source.stat().st_size
    if size > _max_bytes():
        raise ValueError(
            f"File too large ({size} bytes). Max {settings.ingest_max_file_mb} MB."
        )

    workspace = settings.resolve_workspace().resolve()
    dest_dir = inbox_dir(session_id)
    unique = f"{source.stem}-{uuid.uuid4().hex[:8]}{source.suffix.lower()}"
    dest = dest_dir / unique
    shutil.copy2(source, dest)

    rel = dest.resolve().relative_to(workspace).as_posix()
    return Attachment(
        path=rel,
        kind=infer_kind(source),
        original_name=source.name,
        ingested_at=time.time(),
    )
