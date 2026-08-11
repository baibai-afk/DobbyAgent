from __future__ import annotations

from pathlib import Path

from agent.config import get_settings
from agent.ingest.inbox import Attachment, copy_to_inbox
from agent.memory import TaskMemory

_KIND_TOOL_HINTS = {
    "image": "analyze_image or ocr_image",
    "audio": "transcribe_audio",
    "video": "analyze_video",
    "document": "parse_document or read_file",
}


def attach_files(memory: TaskMemory, paths: list[str]) -> list[Attachment]:
    session_id = memory.session_id or "shared"
    attached: list[Attachment] = []
    for raw in paths:
        raw = raw.strip().strip('"').strip("'")
        if not raw:
            continue
        attachment = copy_to_inbox(Path(raw), session_id=session_id)
        if not any(a.path == attachment.path for a in memory.attachments):
            memory.attachments.append(attachment)
        attached.append(attachment)
    return attached


def detach_attachment(memory: TaskMemory, path: str, *, delete_file: bool = True) -> bool:
    target = path.strip()
    if not target:
        return False
    before = len(memory.attachments)
    memory.attachments = [item for item in memory.attachments if item.path != target]
    if len(memory.attachments) == before:
        return False
    if delete_file:
        settings = get_settings()
        file_path = settings.resolve_workspace() / target
        if file_path.is_file():
            try:
                file_path.unlink()
            except OSError:
                pass
    return True


def format_attachments_summary(memory: TaskMemory) -> str:
    if not memory.attachments:
        return ""
    lines = ["Attached files:"]
    for item in memory.attachments:
        hint = _KIND_TOOL_HINTS.get(item.kind, "")
        suffix = f" (try {hint})" if hint else ""
        lines.append(f"- {item.kind}: {item.path} ({item.original_name}){suffix}")
    return "\n".join(lines)


def quick_parse_attachment(attachment: Attachment) -> str:
    settings = get_settings()
    path = settings.resolve_workspace() / attachment.path
    if not path.is_file():
        raise FileNotFoundError(f"Attachment not found: {attachment.path}")
    if attachment.kind == "document":
        from agent.ingest.parsers import parse_document

        return parse_document(path).text
    if attachment.kind == "audio":
        from agent.media import av as av_media

        return av_media.transcribe_audio(path)
    if attachment.kind == "image":
        from agent.media import av as av_media

        return av_media.ocr_image(path)
    if attachment.kind == "video":
        from agent.media import av as av_media

        return av_media.analyze_video_frames(path, "Summarize what happens in this video.")
    return path.read_text(encoding="utf-8", errors="replace")
