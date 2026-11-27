"""First-byte watchdog: fail fast on a stalled LLM endpoint instead of burning llm_timeout.

The user-visible symptom this guards against: "API 迟迟未返回响应（已等待 300 秒）"
after five minutes of silence, because a queued/hung endpoint can only be caught by
the read timeout and retries were hidden inside litellm.
"""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from agent.llm import (
    LLMClient,
    _close_llm_stream,
    _friendly_llm_error,
    first_byte_deadline,
)


class _Settings:
    def __init__(self, *, deadline: int, timeout: int = 300, retries: int = 1) -> None:
        self.llm_first_byte_timeout = deadline
        self.llm_timeout = timeout
        self.llm_retries = retries


def _chunk(text: str) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=SimpleNamespace(content=text, tool_calls=None))],
        usage=None,
    )


class _StallingStream:
    """Blocks until closed, then raises — mimics a hung SSE connection."""

    def __init__(self) -> None:
        self.closed = threading.Event()

    def __iter__(self):
        self.closed.wait(10)
        raise RuntimeError("stream closed by watchdog")

    def close(self) -> None:
        self.closed.set()


class _GoodStream:
    def __init__(self, text: str = "hello") -> None:
        self._text = text
        self.closed = False

    def __iter__(self):
        yield _chunk(self._text)

    def close(self) -> None:
        self.closed = True


def test_first_byte_deadline_disabled_with_zero() -> None:
    assert first_byte_deadline(_Settings(deadline=0)) == 0.0


def test_first_byte_deadline_is_capped_by_llm_timeout() -> None:
    assert first_byte_deadline(_Settings(deadline=600, timeout=90)) == 90.0


def test_stalled_stream_retries_once_on_a_fresh_connection() -> None:
    settings = _Settings(deadline=1, retries=1)
    streams = [_StallingStream(), _GoodStream("recovered")]
    calls: list[dict] = []

    def fake_completion(**kwargs):
        calls.append(kwargs)
        return streams[len(calls) - 1]

    with patch("agent.llm.get_settings", return_value=settings), patch(
        "agent.llm.completion", side_effect=fake_completion
    ):
        chunks = list(LLMClient("deepseek/deepseek-chat").stream_complete([{"role": "user", "content": "hi"}]))

    assert len(calls) == 2, "a stalled first attempt must be retried exactly once"
    assert "".join(c.text or "" for c in chunks if not c.done) == "recovered"
    final = [c for c in chunks if c.done][0].final or {}
    assert final.get("content") == "recovered"
    # Retry layer must be ours, not litellm's (which hid the retry from the user).
    assert all(call.get("num_retries") == 0 for call in calls)


def test_stalled_stream_fails_fast_and_reports_real_wait() -> None:
    settings = _Settings(deadline=1, retries=0)
    with patch("agent.llm.get_settings", return_value=settings), patch(
        "agent.llm.completion", side_effect=lambda **_: _StallingStream()
    ):
        started = time.monotonic()
        with pytest.raises(RuntimeError) as excinfo:
            list(LLMClient("deepseek/deepseek-chat").stream_complete([{"role": "user", "content": "hi"}]))
        elapsed = time.monotonic() - started

    assert elapsed < 8, f"must not wait for the 300s read timeout, waited {elapsed:.1f}s"
    assert "已自动重试" not in str(excinfo.value), "no retry happened, so the message must not claim one"


def test_timeout_message_reports_elapsed_and_only_claims_real_retries() -> None:
    retried = _friendly_llm_error(TimeoutError("read timeout"), "m", "zh", elapsed=61.4, retried=True)
    assert "已等待 61 秒" in retried
    assert "已自动重试一次" in retried
    assert "调大" in retried

    plain = _friendly_llm_error(TimeoutError("read timeout"), "m", "zh", elapsed=61.4, retried=False)
    assert "已等待 61 秒" in plain
    assert "已自动重试" not in plain


def test_close_llm_stream_releases_the_inner_httpx_stream() -> None:
    """litellm's CustomStreamWrapper only has async aclose(); closing it must
    still tear down the socket, otherwise cancels keep streaming in background."""

    class _Inner:
        def __init__(self) -> None:
            self.closed = False

        def close(self) -> None:
            self.closed = True

    class _Wrapper:
        def __init__(self) -> None:
            self.completion_stream = _Inner()

        async def aclose(self) -> None:  # pragma: no cover - must not be needed
            raise AssertionError("aclose() must not be the only close path")

    wrapper = _Wrapper()
    _close_llm_stream(wrapper)
    assert wrapper.completion_stream.closed
