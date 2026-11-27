import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from agent.llm import StreamChunk
from agent.loop import AgentLoop
from agent.memory import TaskMemory
from agent.config import reset_settings


class TestLlmWaitProgress(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    @patch("agent.loop.get_settings")
    def test_nonstream_emits_waiting_status_while_llm_blocks(self, mock_settings) -> None:
        settings = MagicMock()
        settings.llm_stream_enabled = False
        mock_settings.return_value = settings

        mem = TaskMemory()
        mem.client_locale = "zh"
        mem.messages = [{"role": "user", "content": "hi"}]
        out: dict = {}

        llm = MagicMock()

        def slow_complete(*_a, **_k):
            time.sleep(0.8)
            return {"content": "ok", "tool_calls": [], "usage": {}, "cost": 0}

        llm.complete.side_effect = slow_complete
        llm.model = "test-model"

        loop = AgentLoop()
        loop.llm = llm

        events = list(
            loop._call_llm_with_progress(
                mem,
                step=1,
                messages=mem.messages,
                tools=None,
                out=out,
            )
        )

        types = [e.type for e in events]
        self.assertEqual(types[0], "status")
        self.assertIn("正在等待模型", events[0].content)
        self.assertIn("response", out)
        self.assertEqual(out["response"]["content"], "ok")
        # Heartbeat may or may not fire depending on timing; waiting status is required.
        self.assertTrue(any(e.type == "status" for e in events))

    @patch("agent.loop.get_settings")
    def test_stream_forwards_thought_deltas(self, mock_settings) -> None:
        settings = MagicMock()
        settings.llm_stream_enabled = True
        mock_settings.return_value = settings

        mem = TaskMemory()
        out: dict = {}
        llm = MagicMock()

        def stream(*_a, **_k):
            yield StreamChunk(text="Hello")
            yield StreamChunk(
                done=True,
                final={"content": "Hello", "tool_calls": [], "usage": {}, "cost": 0},
            )

        llm.stream_complete.side_effect = stream
        llm.model = "test-model"

        loop = AgentLoop()
        loop.llm = llm

        events = list(
            loop._call_llm_with_progress(
                mem,
                step=2,
                messages=[{"role": "user", "content": "x"}],
                tools=None,
                out=out,
            )
        )
        deltas = [e for e in events if e.type == "thought_delta"]
        self.assertEqual(len(deltas), 1)
        self.assertEqual(deltas[0].content, "Hello")
        self.assertEqual(out["response"]["content"], "Hello")

    @patch("agent.loop.get_settings")
    def test_cancel_during_wait(self, mock_settings) -> None:
        settings = MagicMock()
        settings.llm_stream_enabled = False
        mock_settings.return_value = settings

        mem = TaskMemory()
        mem.cancel_event = threading.Event()
        out: dict = {}
        llm = MagicMock()

        def slow_complete(*_a, **_k):
            time.sleep(2.0)
            return {"content": "late", "tool_calls": [], "usage": {}, "cost": 0}

        llm.complete.side_effect = slow_complete
        loop = AgentLoop()
        loop.llm = llm

        mem.cancel_event.set()
        events = list(
            loop._call_llm_with_progress(
                mem,
                step=1,
                messages=[{"role": "user", "content": "x"}],
                tools=None,
                out=out,
            )
        )
        self.assertTrue(out.get("cancelled"))
        self.assertIn("interrupted", [e.type for e in events])

    @patch("agent.loop.execute_tool_calls")
    def test_tool_progress_joins_worker_on_cancel(self, mock_execute) -> None:
        join_called = threading.Event()

        def slow_execute(*_a, **_k):
            time.sleep(1.5)
            return []

        original_join = threading.Thread.join

        def tracking_join(self, timeout=None):
            join_called.set()
            return original_join(self, timeout=timeout)

        mock_execute.side_effect = slow_execute

        mem = TaskMemory()
        mem.cancel_event = threading.Event()
        loop = AgentLoop()
        loop.registry = MagicMock()

        calls = [{"name": "read_file", "arguments": {"path": "x"}}]

        gen = loop._execute_tools_with_progress(mem, step=1, tool_label="read_file", calls=calls)
        mem.cancel_event.set()

        with patch.object(threading.Thread, "join", tracking_join):
            events = list(gen)

        self.assertTrue(join_called.is_set())
        self.assertIn("interrupted", [e.type for e in events])

    @patch("agent.loop.get_settings")
    def test_llm_wait_status_is_transient(self, mock_settings) -> None:
        settings = MagicMock()
        settings.llm_stream_enabled = False
        mock_settings.return_value = settings

        mem = TaskMemory()
        mem.client_locale = "zh"
        mem.messages = [{"role": "user", "content": "hi"}]
        out: dict = {}
        llm = MagicMock()
        llm.complete.return_value = {"content": "ok", "tool_calls": [], "usage": {}, "cost": 0}
        llm.model = "test-model"

        loop = AgentLoop()
        loop.llm = llm
        events = list(
            loop._call_llm_with_progress(mem, step=1, messages=mem.messages, tools=None, out=out)
        )
        wait = [e for e in events if e.type == "status"][0]
        # Progress pings must be UI-only so they never become timeline rows.
        self.assertTrue(wait.metadata.get("transient"))
        self.assertFalse(any(e.metadata.get("transient") for e in mem.events))

    def test_tool_progress_ping_is_transient_and_unpersisted(self) -> None:
        mem = TaskMemory()
        mem.client_locale = "zh"

        events = list(AgentLoop()._emit_tool_running_status(mem, step=1, tool_name="list_skills"))

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].type, "status")
        self.assertTrue(events[0].metadata.get("transient"))
        self.assertIn("列出技能", events[0].content)
        self.assertEqual(mem.events, [])


if __name__ == "__main__":
    unittest.main()
