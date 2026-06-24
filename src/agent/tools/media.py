from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.llm import LLMClient
from agent.tools.base import Tool, ToolResult


def _media_dir(sub: str) -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "media" / sub
    path.mkdir(parents=True, exist_ok=True)
    return path


def _resolve_path(path: str) -> Path:
    candidate = Path(path)
    if candidate.is_absolute():
        return candidate
    return get_settings().resolve_workspace() / candidate


class AnalyzeImageTool(Tool):
    name = "analyze_image"
    description = "Analyze an image file with a vision-capable model. Ask a specific question."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Image file path"},
                "question": {
                    "type": "string",
                    "description": "What to analyze or answer about the image",
                },
            },
            "required": ["path", "question"],
        }

    def run(self, path: str, question: str, **_: Any) -> ToolResult:
        image_path = _resolve_path(path)
        if not image_path.is_file():
            return ToolResult(success=False, output=f"Image not found: {image_path}")
        try:
            client = LLMClient()
            result = client.complete_vision(question=question, image_paths=[image_path])
            return ToolResult(success=True, output=result["content"])
        except RuntimeError as exc:
            return ToolResult(success=False, output=str(exc))


class GenerateImageTool(Tool):
    name = "generate_image"
    description = "Generate an image from a text prompt and save to workspace."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Image description"},
                "save_path": {
                    "type": "string",
                    "description": "Optional output path (default .agent/media/images/)",
                },
            },
            "required": ["prompt"],
        }

    def run(self, prompt: str, save_path: str | None = None, **_: Any) -> ToolResult:
        if save_path:
            target = _resolve_path(save_path)
        else:
            target = _media_dir("images") / f"gen-{int(time.time())}.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            client = LLMClient()
            data = client.generate_image(prompt)
            target.write_bytes(data)
            return ToolResult(success=True, output=f"Image saved: {target}")
        except RuntimeError as exc:
            return ToolResult(success=False, output=str(exc))


class TextToSpeechTool(Tool):
    name = "text_to_speech"
    description = "Convert text to speech audio (LiteLLM/OpenAI TTS or edge-tts)."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Text to speak"},
                "save_path": {
                    "type": "string",
                    "description": "Optional output path (default .agent/media/audio/)",
                },
                "provider": {
                    "type": "string",
                    "description": "auto | litellm | edge_tts",
                },
                "style": {
                    "type": "string",
                    "enum": ["neutral", "formal", "casual"],
                    "default": "neutral",
                },
            },
            "required": ["text"],
        }

    def run(
        self,
        text: str,
        save_path: str | None = None,
        provider: str | None = None,
        style: str = "neutral",
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if style == "formal":
            provider = provider or "litellm"
        elif style == "casual":
            provider = provider or "edge_tts"
        if save_path:
            target = _resolve_path(save_path)
        else:
            target = _media_dir("audio") / f"tts-{int(time.time())}.mp3"
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            client = LLMClient()
            data = client.text_to_speech(text, provider=provider)
            target.write_bytes(data)
            return ToolResult(success=True, output=f"Audio saved: {target}")
        except RuntimeError as exc:
            return ToolResult(success=False, output=str(exc))
