"""End-to-end smoke test: HTTP → SSE → real AgentLoop → final answer.

Unit tests cover individual pieces. This covers the *seam* between them —
app wiring, SSE framing, session persistence, the real tool registry and
delivery — which is exactly where integration-only breakage hides (a bad asar
layout, an event type that never reaches the timeline, a broken route).

The model is faked so the test is hermetic and fast; everything else is real.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from agent.desktop.api import create_app
from agent.llm import StreamChunk


class _FinishLLM:
    """Fake model that immediately declares the task finished."""

    summary = "已完成冒烟测试目标。"

    def __init__(self, model: str | None = None) -> None:
        self.model = model or "fake-model"

    def _payload(self) -> dict:
        return {
            "content": self.summary,
            "tool_calls": [
                {
                    "id": "call-1",
                    "name": "finish_task",
                    "arguments": json.dumps({"summary": self.summary}),
                }
            ],
            "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
            "cost": 0.0,
        }

    def complete(self, messages, tools=None, *, memory=None, prepared=False):
        return self._payload()

    def stream_complete(self, messages, tools=None, *, memory=None, prepared=False):
        payload = self._payload()
        yield StreamChunk(text=self.summary, done=True, final=payload)


def _parse_sse(body: str) -> list[dict]:
    """Collect all ``data:`` payloads from an SSE response body."""
    events: list[dict] = []
    for line in body.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        raw = line[len("data:") :].strip()
        if not raw or raw == "{}":
            continue
        try:
            events.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return events


class TestEndToEndSmoke(unittest.TestCase):
    def setUp(self) -> None:
        from agent import config as config_mod
        from agent.desktop import chat as chat_mod

        self._tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self._tmp.name)

        config_mod.reset_settings()
        # Remember the process-wide settings so tearDown can hand them back —
        # leaving the temp workspace installed would leak into every later test
        # (and, via update_settings' cwd bootstrap, into the real settings file).
        self._previous_settings = config_mod._settings
        # Point the whole backend at a throwaway workspace so the test never
        # touches the user's real sessions or run traces.
        config_mod._settings = config_mod.Settings().model_copy(
            update={"workspace_root": self.workspace}
        )

        chat_mod._runtimes.clear()
        self.client = TestClient(create_app())

    def tearDown(self) -> None:
        from agent import config as config_mod
        from agent.desktop import chat as chat_mod

        chat_mod._runtimes.clear()
        config_mod._settings = self._previous_settings
        self._tmp.cleanup()

    def _send(self, message: str) -> tuple[int, list[dict]]:
        with patch("agent.loop.LLMClient", _FinishLLM):
            response = self.client.post("/api/chat/stream", json={"message": message})
        self.assertEqual(response.status_code, 200, response.text)
        return response.status_code, _parse_sse(response.text)

    def test_full_turn_reaches_final(self) -> None:
        _status, events = self._send("说一句你好")

        final = [event for event in events if event.get("type") == "final"]
        self.assertTrue(final, f"no final event in: {[e.get('type') for e in events]}")
        self.assertIn("已完成冒烟测试目标", final[-1].get("content", ""))

    def test_tool_call_and_result_are_streamed(self) -> None:
        _status, events = self._send("随便做点什么")

        types = [event.get("type") for event in events]
        self.assertIn("tool_call", types)
        self.assertIn("tool_result", types)
        tool_call = next(event for event in events if event.get("type") == "tool_call")
        self.assertEqual(tool_call.get("content"), "finish_task")

    def test_usage_is_reported_for_cost_display(self) -> None:
        _status, events = self._send("统计一下用量")

        usage = [event for event in events if event.get("type") == "usage"]
        self.assertTrue(usage, "usage event missing — cost display would stay empty")
        self.assertEqual(usage[-1]["metadata"]["total_tokens"], 20)

    def test_session_is_persisted_and_listed(self) -> None:
        _status, events = self._send("记一下这条会话")

        session_ids = {
            event["metadata"].get("session_id")
            for event in events
            if isinstance(event.get("metadata"), dict)
        }
        session_ids.discard(None)

        listed = self.client.get("/api/sessions").json()
        self.assertTrue(listed, "session was not persisted after a completed turn")

    def test_search_finds_the_session_message(self) -> None:
        self._send("关于独特关键词 zzqqxx 的会话")

        hits = self.client.get("/api/sessions/search", params={"q": "zzqqxx"}).json()
        self.assertTrue(hits, "session search returned nothing for a stored message")

    def test_runs_api_exposes_the_trace(self) -> None:
        self._send("生成一次运行记录")

        payload = self.client.get("/api/runs").json()
        self.assertTrue(payload["enabled"], "trace recording should be on by default")
        self.assertTrue(payload["runs"], "no run trace was recorded")

        run_id = payload["runs"][0]["run_id"]
        detail = self.client.get(f"/api/runs/{run_id}").json()
        self.assertEqual(detail["meta"]["run_id"], run_id)
        self.assertTrue(detail["events"], "run trace had no events")

    def test_missing_run_returns_404(self) -> None:
        response = self.client.get("/api/runs/does-not-exist")
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
