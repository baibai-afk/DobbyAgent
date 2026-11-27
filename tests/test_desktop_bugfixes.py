import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.desktop.chat import (
    SessionBusyError,
    SessionRuntime,
    claim_runtime_run,
    prepare_runtime_for_turn,
)
from agent.loop import AgentLoop
from agent.memory import AgentEvent, PendingInteraction, TaskMemory
from agent.tools.base import ToolRegistry


class TestSessionDetailTurns(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_interrupted_closes_turn_group(self) -> None:
        from agent.session_store import get_session_detail_from_memory

        mem = TaskMemory(session_id="s1", title="t")
        mem.messages = [
            {"role": "user", "content": "first"},
            {"role": "user", "content": "second"},
        ]
        mem.events = [
            AgentEvent(type="thought", content="a", metadata={}),
            AgentEvent(type="interrupted", content="Cancelled", metadata={}),
            AgentEvent(type="status", content="b", metadata={}),
            AgentEvent(type="final", content="done", metadata={}),
        ]
        detail = get_session_detail_from_memory(mem)
        self.assertEqual(len(detail["turns"]), 4)  # user, agent, user, agent
        first_agent = detail["turns"][1]
        self.assertEqual(first_agent["role"], "agent")
        types = [e["type"] for e in first_agent["events"]]
        self.assertIn("interrupted", types)
        second_agent = detail["turns"][3]
        self.assertEqual(second_agent["content"], "done")

    def test_pending_exposed(self) -> None:
        from agent.session_store import get_session_detail_from_memory

        mem = TaskMemory(session_id="s2", title="t")
        mem.pending = PendingInteraction(
            kind="ask_user",
            tool_call={"name": "ask_user", "arguments": {"question": "OK?"}},
            step=1,
        )
        detail = get_session_detail_from_memory(mem)
        self.assertIsNotNone(detail["pending"])
        self.assertEqual(detail["pending"]["kind"], "ask_user")


class TestPlanProgressUpsert(unittest.TestCase):
    def test_updates_existing_progress_message(self) -> None:
        mem = TaskMemory()
        mem.plan_total_steps = 3
        mem.subtasks = ["a", "b"]
        mem.sync_plan_progress_message()
        mem.subtasks = ["b"]
        mem.sync_plan_progress_message()
        progress_msgs = [
            m
            for m in mem.messages
            if m.get("role") == "assistant" and str(m.get("content", "")).startswith("Plan progress")
        ]
        self.assertEqual(len(progress_msgs), 1)


class TestClaimRuntime(unittest.TestCase):
    def test_second_claim_raises(self) -> None:
        mem = TaskMemory(session_id="busy")
        runtime = SessionRuntime(memory=mem, agent=MagicMock())
        claim_runtime_run(runtime)
        with self.assertRaises(SessionBusyError):
            claim_runtime_run(runtime)

    def test_prepare_runtime_cancel_replace(self) -> None:
        mem = TaskMemory(session_id="replace")
        runtime = SessionRuntime(memory=mem, agent=MagicMock())
        prepare_runtime_for_turn(runtime)
        self.assertTrue(runtime.running)

        def release_worker() -> None:
            time.sleep(0.08)
            with runtime.lock:
                runtime.running = False

        threading.Thread(target=release_worker, daemon=True).start()
        prepare_runtime_for_turn(runtime, wait_timeout=2.0)
        self.assertTrue(runtime.running)
        self.assertFalse(runtime.memory.cancel_event.is_set())


class TestEmptyResponseNotFinal(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    @patch("agent.loop.build_agent_registry")
    @patch("agent.loop.get_settings")
    def test_empty_content_emits_error(self, mock_settings, mock_build) -> None:
        settings = MagicMock()
        settings.llm_stream_enabled = False
        settings.session_checkpoint_steps = 0
        settings.paor_enabled = False
        settings.routing_enabled = False
        settings.rag_enabled = False
        settings.rag_auto_index = False
        settings.rag_auto_recall = False
        settings.memory_auto_recall = False
        settings.lessons_auto_recall = False
        settings.memory_tiered_recall_enabled = False
        settings.trace_enabled = False
        settings.max_steps = 5
        settings.guardrails_enabled = False
        settings.guardrails_block_output = False
        settings.skills_auto_match = False
        settings.enable_planning = False
        settings.require_tool_approval = False
        settings.schema_trim_enabled = False
        settings.output_format = "markdown"
        mock_settings.return_value = settings
        mock_build.return_value = ToolRegistry()

        llm = MagicMock()
        llm.model = "test"
        llm.complete.return_value = {
            "content": "",
            "tool_calls": [],
            "usage": {},
            "cost": 0,
        }
        loop = AgentLoop(registry=ToolRegistry())
        loop.llm = llm
        events = list(loop.run_stream("hi", memory=TaskMemory()))
        types = [e.type for e in events]
        self.assertIn("error", types)
        self.assertNotIn("final", types)


if __name__ == "__main__":
    unittest.main()
