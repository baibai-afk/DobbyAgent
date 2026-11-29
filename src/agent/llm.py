from __future__ import annotations
import logging


import json
import os
import inspect
import threading
import time
from dataclasses import dataclass
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

import litellm
from litellm import completion

from agent.litellm_http import install_litellm_http_sessions
from agent.config import get_settings
from agent.context import (
    flatten_tool_messages_for_llm,
    prepare_messages_for_tool_api,
    repair_changed_messages,
    repair_tool_call_messages,
)
from agent.custom_models import litellm_extras_for_model
from agent.tools.cancel import is_cancelled

logger = logging.getLogger(__name__)

litellm.suppress_debug_info = True
install_litellm_http_sessions()


@dataclass
class StreamChunk:
    text: str | None = None
    done: bool = False
    final: dict[str, Any] | None = None


def request_timeout(read_seconds: int | float | None = None) -> Any:
    """Build a layered request timeout.

    A single integer timeout makes unreachable hosts hang for the full duration.
    Layering keeps connection failures fast (20s) while giving slow models all the
    read time they need, and never allows a stream to be cut short by httpx's
    5-second default.
    """
    read = max(30.0, float(read_seconds or 300))
    try:
        import httpx

        return httpx.Timeout(connect=20.0, read=read, write=60.0, pool=30.0)
    except Exception:  # pragma: no cover - httpx is a hard dependency  # noqa: BLE001
        return read


def first_byte_deadline(settings: Any) -> float:
    """Seconds allowed before the first byte of a response; 0 disables the guard."""
    try:
        raw = int(getattr(settings, "llm_first_byte_timeout", 0) or 0)
    except (TypeError, ValueError):
        return 0.0
    if raw <= 0:
        return 0.0
    hard = max(30, int(getattr(settings, "llm_timeout", 300) or 300))
    return float(min(raw, hard))


class _FirstByteWatchdog:
    """Abort a request that produced no data within ``seconds``.

    Reading a stream is blocking, so closing the response from a timer thread is
    the only portable way to enforce a first-byte deadline; the reader then
    raises and the normal retry path takes over.
    """

    def __init__(self, response: Any, seconds: float) -> None:
        self.fired = False
        self._response = response
        self._timer = threading.Timer(seconds, self._fire)
        self._timer.daemon = True
        self._timer.start()

    def _fire(self) -> None:
        self.fired = True
        _close_llm_stream(self._response)

    def cancel(self) -> None:
        self._timer.cancel()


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
            "num_retries": 0,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        if "deepseek" in self.model.lower():
            kwargs["drop_params"] = True
        kwargs.update(litellm_extras_for_model(self.model))

        # Retries live here (not in litellm's num_retries) so the user-facing
        # message can state truthfully whether anything was retried, and so a
        # hung endpoint cannot silently burn llm_timeout a second time.
        deadline = first_byte_deadline(settings)
        attempts = 1 + max(0, int(getattr(settings, "llm_retries", 1) or 0))
        started = time.monotonic()
        retried = False
        response: Any = None
        last_exc: Exception | None = None

        for attempt in range(attempts):
            # Non-streaming calls return nothing until the model is done, so the
            # guard can only be applied to the probe attempt: the retry gets the
            # full llm_timeout so a genuinely slow generation is not cut off.
            timeout_s = deadline if (attempt == 0 and deadline) else settings.llm_timeout
            try:
                response = self._open_completion(messages, kwargs, timeout_s, memory)
                break
            except Exception as exc:  # noqa: BLE001 - classified into a friendly message by _retry_or_raise
                last_exc = exc
                self._retry_or_raise(
                    exc,
                    attempt=attempt,
                    attempts=attempts,
                    retried=retried,
                    started=started,
                    memory=memory,
                )
                retried = True

        if response is None:  # pragma: no cover - defensive; loop always returns or raises
            raise RuntimeError(
                _friendly_llm_error(
                    last_exc or RuntimeError("no response"),
                    self.model,
                    _memory_locale(memory),
                    elapsed=time.monotonic() - started,
                    retried=retried,
                )
            ) from last_exc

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

    def _open_completion(
        self,
        messages: list[dict[str, Any]],
        base_kwargs: dict[str, Any],
        timeout_s: int | float,
        memory: Any | None,
    ) -> Any:
        """One non-streaming call, with the tool-history repair fallback."""
        kwargs = {**base_kwargs, "timeout": request_timeout(timeout_s)}
        try:
            return completion(**kwargs)
        except Exception as exc:
            if not _is_tool_protocol_error(exc):
                raise
            flattened = flatten_tool_messages_for_llm(messages)
            if memory is not None:
                memory.messages = flattened
                memory.invalidate_llm_view()
            kwargs["messages"] = flattened
            return completion(**kwargs)

    def _retry_or_raise(
        self,
        exc: Exception,
        *,
        attempt: int,
        attempts: int,
        retried: bool,
        started: float,
        memory: Any | None,
    ) -> None:
        """Sleep and return when another attempt is worthwhile; otherwise raise."""
        if attempt + 1 < attempts and _is_transient_network_error(exc):
            logger.warning(
                "LLM %s attempt %d/%d failed after %.1fs (%s: %s); retrying",
                self.model,
                attempt + 1,
                attempts,
                time.monotonic() - started,
                type(exc).__name__,
                str(exc)[:200],
            )
            time.sleep(_retry_backoff_seconds(attempt))
            return
        raise RuntimeError(
            _friendly_llm_error(
                exc,
                self.model,
                _memory_locale(memory),
                elapsed=time.monotonic() - started,
                retried=retried,
            )
        ) from exc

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
            "num_retries": 0,
            "stream": True,
            # Streaming responses carry no usage unless asked; without this the
            # UI token counter stays at zero for the whole session. Providers
            # that don't know the parameter drop it via drop_params.
            "stream_options": {"include_usage": True},
            "drop_params": True,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        kwargs.update(litellm_extras_for_model(self.model))

        deadline = first_byte_deadline(settings)
        attempts = 1 + max(0, int(getattr(settings, "llm_retries", 1) or 0))
        started = time.monotonic()
        retried = False

        content_parts: list[str] = []
        tool_acc: dict[int, dict[str, Any]] = {}
        last_chunk: Any = None
        usage_seen: Any = None
        response: Any = None
        attempt = 0

        while True:
            # For streams the httpx read timeout applies to EVERY gap between
            # chunks, so it must stay at the full budget; the first-byte guard is
            # enforced separately by _FirstByteWatchdog below.
            try:
                response = self._open_completion(
                    messages, kwargs, settings.llm_timeout, memory
                )
            except Exception as exc:  # noqa: BLE001 - classified into a friendly message by _retry_or_raise
                self._retry_or_raise(
                    exc,
                    attempt=attempt,
                    attempts=attempts,
                    retried=retried,
                    started=started,
                    memory=memory,
                )
                retried = True
                attempt += 1
                continue

            watchdog: _FirstByteWatchdog | None = None
            if deadline:
                watchdog = _FirstByteWatchdog(response, deadline)

            failure: Exception | None = None
            try:
                for chunk in response:
                    if watchdog is not None:
                        # First byte arrived: from here the httpx read timeout
                        # governs (no false aborts during slow generations).
                        watchdog.cancel()
                        watchdog = None
                    if is_cancelled(memory):
                        _close_llm_stream(response)
                        return
                    last_chunk = chunk
                    chunk_usage = getattr(chunk, "usage", None)
                    if chunk_usage is not None and int(
                        getattr(chunk_usage, "total_tokens", 0) or 0
                    ) + int(getattr(chunk_usage, "prompt_tokens", 0) or 0) > 0:
                        # Providers either report cumulative usage per chunk or
                        # once on the final chunk — keep the last non-empty one.
                        usage_seen = chunk_usage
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
            except Exception as exc:  # noqa: BLE001 - mid-stream transport errors are classified below
                failure = exc
            finally:
                if watchdog is not None:
                    watchdog.cancel()

            stalled = bool(watchdog is not None and watchdog.fired)
            if failure is None and not stalled:
                break

            _close_llm_stream(response)
            # Only safe to retry when nothing has been streamed to the caller yet.
            nothing_streamed = not content_parts and not tool_acc
            if stalled and nothing_streamed:
                # A closed stream may end cleanly instead of raising; normalise it.
                failure = TimeoutError(
                    f"no data received within {int(deadline)}s (first-byte timeout)"
                )
            if nothing_streamed and (stalled or _is_transient_network_error(failure)):
                self._retry_or_raise(
                    failure,
                    attempt=attempt,
                    attempts=attempts,
                    retried=retried,
                    started=started,
                    memory=memory,
                )
                retried = True
                attempt += 1
                last_chunk = None
                continue
            raise RuntimeError(
                _friendly_llm_error(
                    failure,
                    self.model,
                    _memory_locale(memory),
                    elapsed=time.monotonic() - started,
                    retried=retried,
                )
            ) from failure

        if is_cancelled(memory):
            _close_llm_stream(response)
            return

        message = _build_streamed_message(content_parts, tool_acc)
        usage = _extract_usage(usage_seen if usage_seen is not None else last_chunk)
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


def _run_coroutine_sync(coro: Any) -> None:
    """Run a coroutine to completion from sync code, even inside a running loop."""
    import asyncio

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(coro)
        return
    loop = asyncio.get_running_loop()
    future = asyncio.run_coroutine_threadsafe(coro, loop)
    try:
        future.result(timeout=2.0)
    except Exception:
        logger.debug("_run_coroutine_sync suppressed exception", exc_info=True)


def _close_llm_stream(response: Any) -> None:
    """Abort an in-flight stream so the socket is actually released.

    litellm's ``CustomStreamWrapper`` exposes only an async ``aclose()`` — the old
    code called it without awaiting, so nothing was ever closed: cancelled runs
    kept the HTTP response open (leaking sockets until WinError 10048) and a
    watchdog could not interrupt a stalled read. Closing the inner OpenAI/httpx
    stream is what actually tears the connection down.
    """
    close = getattr(response, "close", None)
    if callable(close):
        try:
            close()
            return
        except Exception:
            logger.debug("_close_llm_stream close() failed", exc_info=True)
    for attr in ("completion_stream", "response"):
        inner = getattr(response, attr, None)
        inner_close = getattr(inner, "close", None)
        if callable(inner_close):
            try:
                inner_close()
                return
            except Exception:
                logger.debug("_close_llm_stream inner close failed", exc_info=True)
    aclose = getattr(response, "aclose", None)
    if callable(aclose):
        try:
            coro = aclose()
            if inspect.isawaitable(coro):
                _run_coroutine_sync(coro)
        except Exception:
            logger.debug("_close_llm_stream aclose failed", exc_info=True)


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
    if usage is None and getattr(response, "prompt_tokens", None) is not None:
        # A bare Usage object (e.g. from a streaming chunk), not a response.
        usage = response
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
    except Exception:  # noqa: BLE001 - surfaced to caller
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


_TRANSIENT_ERROR_HINTS = (
    "timeout",
    "timed out",
    "connection",
    "connect error",
    "connection reset",
    "connection aborted",
    "ssl",
    "unexpected_eof",
    "temporarily unavailable",
    "server disconnected",
    "remote protocol error",
    "502",
    "503",
    "504",
    "429",
    "rate limit",
    "10048",
    "wsaeaddrinuse",
)

_AUTH_ERROR_HINTS = ("authentication", "api key", "401", "403", "invalid_api_key")


_BALANCE_ERROR_MARKERS: tuple[str, ...] = (
    "insufficient balance",
    "insufficient_quota",
    "insufficient quota",
    "insufficient_user_quota",
    "exceeded your current quota",
    "quota exceeded",
    "account balance",
    "balance is insufficient",
    "billing hard limit",
    "billing_not_active",
    "payment required",
    "credits exhausted",
    "余额不足",
    "账户余额",
    "欠费",
    "超出配额",
    "额度不足",
)


def _is_balance_error(lowered: str) -> bool:
    """Detect provider-side balance / quota exhaustion (billing, HTTP 402)."""
    if any(marker in lowered for marker in _BALANCE_ERROR_MARKERS):
        return True
    # 402 Payment Required, but avoid matching random numbers like "4021".
    compact = lowered.replace(" ", "")
    return '"status_code":402' in compact or "'status_code':402" in compact


def _is_transient_network_error(exc: Exception) -> bool:
    """True for timeouts / dropped connections / rate limits that are worth retrying."""
    message = str(exc).lower()
    if _is_balance_error(message):
        return False
    if any(hint in message for hint in _AUTH_ERROR_HINTS):
        return False
    return any(hint in message for hint in _TRANSIENT_ERROR_HINTS)


def _retry_backoff_seconds(attempt: int) -> float:
    return min(6.0, 1.5 * (2 ** max(0, attempt)))


_LLM_ERROR_TEMPLATES: dict[str, dict[str, str]] = {
    "tool_history": {
        "en": "Model {model}: tool-call message history is invalid; auto-repair was attempted. Start a new conversation or switch models.",
        "zh": "模型 {model}：工具调用消息历史不合法，已自动尝试修复。请新建对话，或切换其它模型。",
    },
    "connect_timeout": {
        "en": "Model {model}: cannot establish a connection (connect timeout, 20s). Check network / proxy / VPN and the API base URL, then retry.",
        "zh": "模型 {model}：无法建立连接（连接超时 20 秒）。请检查网络 / 代理 / VPN 与 API 地址后重试。",
    },
    "read_timeout": {
        "en": "Model {model}: no response from the API{waited}{retry_note}. If it keeps happening: check the API base URL / proxy, or raise 'First-byte timeout' / 'LLM timeout' in Settings → Environment.",
        "zh": "模型 {model}：API 迟迟未返回响应{waited}{retry_note}。若持续出现：请检查 API 地址 / 代理，或在 设置 → 环境配置 中调大「首字节超时」/「LLM 超时」。",
    },
    "waited": {
        "en": " (waited {limit}s)",
        "zh": "（已等待 {limit} 秒）",
    },
    "retry_note": {
        "en": ", auto-retried once",
        "zh": "，已自动重试一次",
    },
    "ssl": {
        "en": "Model {model}: network/SSL connection dropped. Check proxy/VPN, firewall, or retry later.",
        "zh": "模型 {model}：网络 / SSL 连接中断。请检查代理 / VPN、防火墙，或稍后重试。",
    },
    "auth": {
        "en": "Model {model} authentication failed. Check API key in Web settings.",
        "zh": "模型 {model} 鉴权失败。请在设置中检查 API 密钥。",
    },
    "insufficient_balance": {
        "en": "Model {model}: account balance / quota is insufficient. Top up your account or check the usage limit, then retry.",
        "zh": "模型 {model}：账户余额或额度不足，请先充值 / 检查用量额度后再试。",
    },
    "connection": {
        "en": "Cannot reach model {model}. Check network or API base URL.",
        "zh": "无法连接到模型 {model}。请检查网络或 API 地址。",
    },
    "port_conflict": {
        "en": "Model {model}: local port conflict (WinError 10048). Common causes: VPN/proxy (Clash, etc.), too many rapid API retries, or a stuck Orion Agent backend. Quit duplicate instances, restart the app, check proxy settings, wait 1–2 minutes, then retry.",
        "zh": "模型 {model}：本地端口冲突（WinError 10048）。常见原因：VPN / 代理（如 Clash）、API 重试过于频繁，或 Orion Agent 后端卡死。请退出重复实例、重启应用、检查代理设置，等待 1–2 分钟后重试。",
    },
    "generic": {
        "en": "Model {model} call failed: {detail}",
        "zh": "模型 {model} 调用失败：{detail}",
    },
}


def _llm_error_text(key: str, locale: str = "en", **params: Any) -> str:
    variants = _LLM_ERROR_TEMPLATES.get(key, {})
    template = variants.get(locale) or variants.get("en") or key
    try:
        return template.format(**params)
    except KeyError:
        return template


def _memory_locale(memory: Any | None) -> str:
    try:
        from agent.i18n.messages import locale_from_mem

        return locale_from_mem(memory)
    except Exception:  # noqa: BLE001 — never let diagnostics break the call path
        return "en"


def _friendly_llm_error(
    exc: Exception,
    model: str,
    locale: str = "en",
    *,
    elapsed: float | None = None,
    retried: bool = False,
) -> str:
    message = str(exc).strip()
    lowered = message.lower()
    kind = type(exc).__name__.lower()
    if "tool_calls" in lowered and "tool messages" in lowered:
        return _llm_error_text("tool_history", locale, model=model)
    if _is_balance_error(lowered):
        return _llm_error_text("insufficient_balance", locale, model=model)
    is_connect_timeout = "connecttimeout" in kind or "connect timeout" in lowered
    if is_connect_timeout:
        return _llm_error_text("connect_timeout", locale, model=model)
    if "timeout" in lowered or "timed out" in lowered or "timeout" in kind:
        # Report what actually happened: the old text quoted the configured
        # limit (always 300) and claimed a retry that might never have run.
        if elapsed is not None and elapsed >= 1:
            waited = _llm_error_text("waited", locale, limit=int(round(elapsed)))
        else:
            try:
                limit = get_settings().llm_timeout
            except Exception:  # noqa: BLE001 - intentional fallback
                limit = None
            waited = _llm_error_text("waited", locale, limit=limit) if limit else ""
        note = _llm_error_text("retry_note", locale) if retried else ""
        return _llm_error_text("read_timeout", locale, model=model, waited=waited, retry_note=note)
    if "ssl" in lowered or "unexpected_eof" in lowered:
        return _llm_error_text("ssl", locale, model=model)
    if "authentication" in lowered or "api key" in lowered or "401" in lowered:
        return _llm_error_text("auth", locale, model=model)
    if "connection" in lowered or "connect" in lowered:
        return _llm_error_text("connection", locale, model=model)
    if (
        "10048" in message
        or "wsaeaddrinuse" in lowered
        or "套接字地址" in message
        or "只允许使用一次" in message
    ):
        return _llm_error_text("port_conflict", locale, model=model)
    if message:
        return _llm_error_text("generic", locale, model=model, detail=message)
    return _llm_error_text("generic", locale, model=model, detail=exc.__class__.__name__)
