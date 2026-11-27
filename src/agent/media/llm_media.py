from __future__ import annotations

import base64
import mimetypes
from pathlib import Path
from typing import Any

import litellm
from litellm import completion, image_generation

from agent.litellm_http import install_litellm_http_sessions
from agent.config import get_settings
from agent.custom_models import litellm_extras_for_model
from agent.llm import request_timeout

litellm.suppress_debug_info = True
install_litellm_http_sessions()


def _encode_image(path: Path) -> tuple[str, str]:
    mime, _ = mimetypes.guess_type(str(path))
    mime = mime or "image/png"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return mime, data


def _vision_completion_extras(model: str) -> dict[str, Any]:
    extras = dict(litellm_extras_for_model(model))
    if "deepseek" in model.lower():
        extras["drop_params"] = True
    return extras


def complete_vision(
    *,
    model: str,
    question: str,
    image_paths: list[Path],
) -> dict[str, Any]:
    settings = get_settings()
    content: list[dict[str, Any]] = [{"type": "text", "text": question}]
    for path in image_paths:
        mime, data = _encode_image(path)
        content.append({
            "type": "image_url",
            "image_url": {"url": f"data:{mime};base64,{data}"},
        })

    response = completion(
        model=model,
        messages=[{"role": "user", "content": content}],
        timeout=request_timeout(settings.llm_timeout),
        num_retries=settings.llm_retries,
        **(_vision_completion_extras(model)),
    )
    message = response.choices[0].message
    return {
        "content": message.content or "",
        "usage": _extract_usage(response),
        "cost": _extract_cost(response),
    }


def generate_image_bytes(*, model: str, prompt: str, size: str = "1024x1024") -> bytes:
    settings = get_settings()
    response = image_generation(
        model=model,
        prompt=prompt,
        size=size,
        timeout=settings.llm_timeout,
    )
    data = response.data[0]
    if hasattr(data, "b64_json") and data.b64_json:
        return base64.b64decode(data.b64_json)
    if hasattr(data, "url") and data.url:
        import httpx

        return httpx.get(data.url, timeout=60.0).content
    raise RuntimeError("Image generation returned no data")


def text_to_speech_bytes(*, model: str, text: str, voice: str) -> bytes:
    settings = get_settings()
    response = litellm.speech(
        model=model,
        input=text,
        voice=voice,
        timeout=settings.llm_timeout,
    )
    if isinstance(response, bytes):
        return response
    if hasattr(response, "content"):
        return bytes(response.content)
    raise RuntimeError("TTS returned unexpected response")


async def edge_tts_bytes(*, text: str, voice: str) -> bytes:
    import edge_tts

    communicate = edge_tts.Communicate(text, voice=voice)
    chunks: list[bytes] = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            chunks.append(chunk["data"])
    return b"".join(chunks)


def synthesize_speech(text: str, *, provider: str | None = None) -> bytes:
    settings = get_settings()
    chosen = (provider or settings.tts_provider).lower()

    if chosen in {"auto", "litellm"}:
        try:
            return text_to_speech_bytes(
                model="openai/tts-1",
                text=text,
                voice=settings.tts_voice,
            )
        except Exception:
            if chosen == "litellm":
                raise

    if chosen in {"auto", "edge_tts"}:
        import asyncio

        try:
            return asyncio.run(edge_tts_bytes(text=text, voice=settings.edge_tts_voice))
        except ImportError as exc:
            raise RuntimeError(
                'edge-tts not installed. Run: pip install -e ".[web]"'
            ) from exc

    raise RuntimeError(f"Unknown TTS provider: {chosen}")


def _extract_usage(response: Any) -> dict[str, int]:
    usage = getattr(response, "usage", None)
    if usage is None:
        return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
    total = int(getattr(usage, "total_tokens", 0) or (prompt + completion_tokens))
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion_tokens,
        "total_tokens": total,
    }


def _extract_cost(response: Any) -> float:
    try:
        from litellm import completion_cost

        value = completion_cost(completion_response=response)
        return float(value or 0.0)
    except Exception:  # noqa: BLE001 - surfaced to caller
        return 0.0
