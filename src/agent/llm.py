from __future__ import annotations

import json
import os
from dataclasses import dataclass
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

import litellm
from litellm import completion

from agent.config import get_settings
from agent.context import (
    flatten_tool_messages_for_llm,
    prepare_messages_for_tool_api,
    repair_changed_messages,
    repair_tool_call_messages,
)
from agent.custom_models import litellm_extras_for_model
from agent.tools.cancel import is_cancelled

litellm.suppress_debug_info = True


@dataclass
class StreamChunk:
    text: str | None = None
    done: bool = False
    final: dict[str, Any] | None = None


class LLMClient:
    def __init__(self, model: str | None = None) -> None:
        settings = get_settings()
        self.model = model or settings.default_model

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        *,
        memory: Any | None = None,
        prepared: bool = False,
    ) -> dict[str, Any]:
        settings = get_settings()
        if prepared:
            prepared_messages = messages
        else:
            if memory is not None:
                source_repaired = repair_tool_call_messages(messages)
                if repair_changed_messages(messages, source_repaired):
                    memory.messages = source_repaired
                    memory.invalidate_llm_view()
                    messages = memory.messages
            prepared_messages = prepare_messages_for_tool_api(messages)
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": prepared_messages,
            "timeout": settings.llm_timeout,
            "num_retries": settings.llm_retries,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        if "deepseek" in self.model.lower():
            kwargs["drop_params"] = True
        kwargs.update(litellm_extras_for_model(self.model))

        try:
            response = completion(**kwargs)
        except Exception as exc:
            if _is_tool_protocol_error(exc):
                flattened = flatten_tool_messages_for_llm(messages)
                if memory is not None:
                    memory.messages = flattened
                    memory.invalidate_llm_view()
                kwargs["messages"] = flattened
                kwargs["num_retries"] = 0
                try:
                    response = completion(**kwargs)
                except Exception as retry_exc:
                    raise RuntimeError(_friendly_llm_error(retry_exc, self.model)) from retry_exc
            else:
                raise RuntimeError(_friendly_llm_error(exc, self.model)) from exc

        if is_cancelled(memory):
            raise RuntimeError("Cancelled")

        message = response.choices[0].message
        usage = _extract_usage(response)
        cost = _extract_cost(response)
        return {
            "content": message.content or "",
            "tool_calls": _normalize_tool_calls(message),
            "usage": usage,
            "cost": cost,
        }

    def stream_complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        *,
        memory: Any | None = None,
        prepared: bool = False,
    ) -> Iterator[StreamChunk]:
        settings = get_settings()
        if prepared:
            prepared_messages = messages
        else:
            if memory is not None:
                source_repaired = repair_tool_call_messages(messages)
                if repair_changed_messages(messages, source_repaired):
                    memory.messages = source_repaired
                    memory.invalidate_llm_view()
                    messages = memory.messages
            prepared_messages = prepare_messages_for_tool_api(messages)
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": prepared_messages,
            "timeout": settings.llm_timeout,
            "num_retries": settings.llm_retries,
            "stream": True,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        if "deepseek" in self.model.lower():
            kwargs["drop_params"] = True
        kwargs.update(litellm_extras_for_model(self.model))

        try:
            response = completion(**kwargs)
        except Exception as exc:
            if _is_tool_protocol_error(exc):
                flattened = flatten_tool_messages_for_llm(messages)
                if memory is not None:
                    memory.messages = flattened
                    memory.invalidate_llm_view()
                kwargs["messages"] = flattened
                kwargs["num_retries"] = 0
                try:
                    response = completion(**kwargs)
                except Exception as retry_exc:
                    raise RuntimeError(_friendly_llm_error(retry_exc, self.model)) from retry_exc
            else:
                raise RuntimeError(_friendly_llm_error(exc, self.model)) from exc

        content_parts: list[str] = []
        tool_acc: dict[int, dict[str, Any]] = {}
        last_chunk: Any = None

        try:
            for chunk in response:
                if is_cancelled(memory):
                    _close_llm_stream(response)
                    return
                last_chunk = chunk
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if delta.content:
                    content_parts.append(delta.content)
                    yield StreamChunk(text=delta.content)
                if getattr(delta, "tool_calls", None):
                    for tc in delta.tool_calls:
                        idx = int(getattr(tc, "index", 0) or 0)
                        entry = tool_acc.setdefault(
                            idx,
                            {"id": "", "function": {"name": "", "arguments": ""}},
                        )
                        if getattr(tc, "id", None):
                            entry["id"] = tc.id
                        fn = getattr(tc, "function", None)
                        if fn is not None:
                            if getattr(fn, "name", None):
                                entry["function"]["name"] += fn.name
                            if getattr(fn, "arguments", None):
                                entry["function"]["arguments"] += fn.arguments
        except GeneratorExit:
            _close_llm_stream(response)
            raise

        if is_cancelled(memory):
            _close_llm_stream(response)
            return

        message = _build_streamed_message(content_parts, tool_acc)
        usage = _extract_usage(last_chunk) if last_chunk is not None else {}
        cost = _extract_cost(last_chunk) if last_chunk is not None else 0.0
        yield StreamChunk(
            done=True,
            final={
                "content": message.content or "",
                "tool_calls": _normalize_tool_calls(message),
                "usage": usage,
                "cost": cost,
            },
        )

    def stream_text(
        self,
        messages: list[dict[str, Any]],
    ) -> Iterator[str]:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": True,
        }
        kwargs.update(litellm_extras_for_model(self.model))
        response = completion(**kwargs)
        for chunk in response:
            delta = chunk.choices[0].delta
            if delta.content:
                yield delta.content

    def complete_vision(
        self,
        question: str,
        image_paths: list[Path],
        *,
        model: str | None = None,
    ) -> dict[str, Any]:
        from agent.media.llm_media import complete_vision

        settings = get_settings()
        vision_model = model or settings.effective_vision_model()
        try:
            return complete_vision(
                model=vision_model,
                question=question,
                image_paths=image_paths,
            )
        except Exception as exc:
            raise RuntimeError(_friendly_llm_error(exc, vision_model)) from exc

    def generate_image(self, prompt: str, *, size: str = "1024x1024", model: str | None = None) -> bytes:
        from agent.media.llm_media import generate_image_bytes

        settings = get_settings()
        image_model = model or settings.image_model
        try:
            return generate_image_bytes(model=image_model, prompt=prompt, size=size)
        except Exception as exc:
            raise RuntimeError(_friendly_llm_error(exc, image_model)) from exc

    def text_to_speech(self, text: str, *, provider: str | None = None) -> bytes:
        from agent.media.llm_media import synthesize_speech

        try:
            return synthesize_speech(text, provider=provider)
        except Exception as exc:
            raise RuntimeError(f"TTS failed: {exc}") from exc


async def astream_text(
    client: LLMClient,
    messages: list[dict[str, Any]],
) -> AsyncIterator[str]:
    kwargs: dict[str, Any] = {
        "model": client.model,
        "messages": messages,
        "stream": True,
    }
    kwargs.update(litellm_extras_for_model(client.model))
    response = await litellm.acompletion(**kwargs)
    async for chunk in response:
        delta = chunk.choices[0].delta
        if delta.content:
            yield delta.content


def _close_llm_stream(response: Any) -> None:
    close = getattr(response, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass
        return
    aclose = getattr(response, "aclose", None)
    if callable(aclose):
        try:
            aclose()
        except Exception:
            pass


def _normalize_tool_calls(message: Any) -> list[dict[str, Any]]:
    if not getattr(message, "tool_calls", None):
        return []

    normalized: list[dict[str, Any]] = []
    for call in message.tool_calls:
        arguments = call.function.arguments
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                arguments = {"raw": arguments}
        normalized.append(
            {
                "id": call.id or f"call_{len(normalized)}",
                "name": call.function.name,
                "arguments": arguments,
            }
        )
    return normalized


def _build_streamed_message(
    content_parts: list[str],
    tool_acc: dict[int, dict[str, Any]],
) -> Any:
    class _Fn:
        def __init__(self, name: str, arguments: str) -> None:
            self.name = name
            self.arguments = arguments

    class _ToolCall:
        def __init__(self, call_id: str, name: str, arguments: str) -> None:
            self.id = call_id
            self.function = _Fn(name, arguments)

    class _Message:
        def __init__(self, content: str, tool_calls: list[_ToolCall]) -> None:
            self.content = content
            self.tool_calls = tool_calls

    tool_calls: list[_ToolCall] = []
    for idx in sorted(tool_acc):
        entry = tool_acc[idx]
        fn = entry.get("function", {})
        tool_calls.append(
            _ToolCall(
                entry.get("id") or f"call_{idx}",
                str(fn.get("name", "")),
                str(fn.get("arguments", "")),
            )
        )
    return _Message("".join(content_parts), tool_calls)


def _extract_usage(response: Any) -> dict[str, int]:
    usage = getattr(response, "usage", None)
    if usage is None:
        return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion = int(getattr(usage, "completion_tokens", 0) or 0)
    total = int(getattr(usage, "total_tokens", 0) or (prompt + completion))
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": total,
    }


def _extract_cost(response: Any) -> float:
    try:
        from litellm import completion_cost

        value = completion_cost(completion_response=response)
        return float(value or 0.0)
    except Exception:
        hidden = getattr(response, "_hidden_params", {}) or {}
        if isinstance(hidden, dict):
            try:
                return float(hidden.get("response_cost", 0.0) or 0.0)
            except (TypeError, ValueError):
                return 0.0
        return 0.0


def _is_tool_protocol_error(exc: Exception) -> bool:
    message = str(exc).lower()
    if "tool messages" in message and "tool_call" in message:
        return True
    if "must be a response to a preceding message" in message:
        return True
    return "tool_call" in message and (
        "must be followed" in message
        or "insufficient tool" in message
    )


def _friendly_llm_error(exc: Exception, model: str) -> str:
    message = str(exc).strip()
    lowered = message.lower()
    if "tool_calls" in lowered and "tool messages" in lowered:
        return (
            f"Model {model}: tool-call message history is invalid; auto-repair was attempted. "
            "Start a new conversation or switch models."
        )
    if "timeout" in lowered or "timed out" in lowered:
        return f"Model {model} request timed out. Check network or API base URL."
    if "ssl" in lowered or "unexpected_eof" in lowered:
        return (
            f"Model {model}: network/SSL connection dropped. "
            "Check proxy/VPN, firewall, or retry later."
        )
    if "authentication" in lowered or "api key" in lowered or "401" in lowered:
        return f"Model {model} authentication failed. Check API key in Web settings."
    if "connection" in lowered or "connect" in lowered:
        return f"Cannot reach model {model}. Check network or API base URL."
    if message:
        return f"Model {model} call failed: {message}"
    return f"Model {model} call failed: {exc.__class__.__name__}"
