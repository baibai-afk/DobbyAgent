from __future__ import annotations

from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.media import av as av_media
from agent.tools.base import Tool, ToolResult


def _resolve_path(path: str) -> Path:
    settings = get_settings()
    candidate = Path(path)
    if candidate.is_absolute():
        return candidate
    return settings.resolve_workspace() / candidate


class TranscribeAudioTool(Tool):
    name = "transcribe_audio"
    description = "Transcribe speech from an audio file (mp3, wav, m4a) to text."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Audio file path"},
            },
            "required": ["path"],
        }

    def run(self, path: str, **_: Any) -> ToolResult:
        settings = get_settings()
        if not settings.video_enabled:
            return ToolResult(success=False, output="Audio/video tools disabled.")
        target = _resolve_path(path)
        if not target.is_file():
            return ToolResult(success=False, output=f"File not found: {path}")
        try:
            text = av_media.transcribe_audio(target)
        except RuntimeError as exc:
            return ToolResult(success=False, output=str(exc))
        return ToolResult(success=True, output=text or "(empty transcript)")


class OcrImageTool(Tool):
    name = "ocr_image"
    description = "Extract text from an image using OCR (Tesseract) or vision fallback."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Image file path"},
            },
            "required": ["path"],
        }

    def run(self, path: str, **_: Any) -> ToolResult:
        settings = get_settings()
        if not settings.ocr_enabled:
            return ToolResult(success=False, output="OCR is disabled.")
        target = _resolve_path(path)
        if not target.is_file():
            return ToolResult(success=False, output=f"File not found: {path}")
        try:
            text = av_media.ocr_image(target)
        except RuntimeError as exc:
            return ToolResult(success=False, output=str(exc))
        return ToolResult(success=True, output=text or "(no text detected)")


class AnalyzeVideoTool(Tool):
    name = "analyze_video"
    description = "Extract key frames from a video and analyze them with a vision model."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Video file path"},
                "question": {
                    "type": "string",
                    "description": "What to look for in the video",
                    "default": "Summarize what happens in this video.",
                },
            },
            "required": ["path"],
        }

    def run(self, path: str, question: str = "Summarize what happens in this video.", **_: Any) -> ToolResult:
        settings = get_settings()
        if not settings.video_enabled:
            return ToolResult(success=False, output="Video tools disabled.")
        target = _resolve_path(path)
        if not target.is_file():
            return ToolResult(success=False, output=f"File not found: {path}")
        try:
            summary = av_media.analyze_video_frames(target, question)
        except RuntimeError as exc:
            return ToolResult(success=False, output=str(exc))
        return ToolResult(success=True, output=summary)
