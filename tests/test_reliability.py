import threading
import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.memory import AgentEvent, TaskMemory
from agent.schedule.models import ScheduledJob
from agent.schedule.runner import run_scheduled_job
from agent.tool_batch import collect_parallel_batch


class TestCollectParallelBatch(unittest.TestCase):
    def test_batches_readonly_tools(self) -> None:
        calls = [
            {"id": "1", "name": "read_file", "arguments": {"path": "a.txt"}},
            {"id": "2", "name": "list_directory", "arguments": {"path": "."}},
            {"id": "3", "name": "write_file", "arguments": {"path": "b.txt", "content": "x"}},
        ]
        batch, next_index = collect_parallel_batch(calls, 0)
        self.assertEqual(len(batch), 2)
        self.assertEqual(next_index, 2)

    def test_stops_at_approval_tool(self) -> None:
        with patch("agent.tool_batch.get_settings") as mock_settings:
            mock_settings.return_value.require_tool_approval = True
            calls = [
                {"id": "1", "name": "read_file", "arguments": {"path": "a.txt"}},
                {"id": "2", "name": "write_file", "arguments": {"path": "b.txt", "content": "x"}},
            ]
            batch, next_index = collect_parallel_batch(calls, 0)
            self.assertEqual(len(batch), 1)
            self.assertEqual(next_index, 1)


class TestLoopParallelTools(unittest.TestCase):
    def test_execute_tool_calls_loop_batches_readonly(self) -> None:
        from agent.loop import AgentLoop
        from agent.tools.file import ReadFileTool
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.txt").write_text("A", encoding="utf-8")
            (root / "b.txt").write_text("B", encoding="utf-8")

            registry = __import__("agent.tools.base", fromlist=["ToolRegistry"]).ToolRegistry()
            registry.register(ReadFileTool())

            with patch("agent.tools.file.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = root.resolve()
                mem = TaskMemory()
                mem.messages = [{"role": "system", "content": "sys"}, {"role": "user", "content": "go"}]
                agent = AgentLoop(registry=registry)
                tool_calls = [
                    {"id": "1", "name": "read_file", "arguments": {"path": "a.txt"}},
                    {"id": "2", "name": "read_file", "arguments": {"path": "b.txt"}},
                ]
                events = list(
                    agent._execute_tool_calls_loop(mem, 1, None, tool_calls)
                )

        tool_calls_events = [e for e in events if e.type == "tool_call"]
        self.assertEqual(len(tool_calls_events), 2)


class TestLoopCancel(unittest.TestCase):
    @patch("agent.loop.get_settings")
    @patch("agent.loop.LLMClient")
    @patch("agent.loop.build_agent_registry")
    def test_cancel_before_step_emits_interrupted(
        self, mock_registry, mock_llm_cls, mock_settings
    ) -> None:
        from agent.loop import AgentLoop

        settings = MagicMock()
        settings.rag_enabled = False
        settings.rag_auto_index = False
        settings.rag_auto_recall = False
        settings.memory_auto_recall = False
        settings.lessons_auto_recall = False
        settings.trace_enabled = False
        settings.max_steps = 15
        mock_settings.return_value = settings

        registry = MagicMock()
        registry.openai_schemas.return_value = []
        registry.list_tools.return_value = []
        mock_registry.return_value = registry

        llm = MagicMock()
        mock_llm_cls.return_value = llm
        llm.model = "gpt-4o-mini"

        mem = TaskMemory()
        mem.messages = [{"role": "system", "content": "sys"}, {"role": "user", "content": "go"}]
        mem.cancel_event = threading.Event()
        mem.cancel_event.set()

        events = list(AgentLoop().run_stream("go", memory=mem))
        self.assertEqual(events[-1].type, "interrupted")
        llm.complete.assert_not_called()

    def test_cancel_during_tool_loop_emits_interrupted(self) -> None:
        from agent.loop import AgentLoop
        from agent.tools.file import ReadFileTool
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.txt").write_text("A", encoding="utf-8")

            registry = __import__(
                "agent.tools.base", fromlist=["ToolRegistry"]
            ).ToolRegistry()
            registry.register(ReadFileTool())

            with patch("agent.tools.file.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = root.resolve()
                mem = TaskMemory()
                mem.messages = [
                    {"role": "system", "content": "sys"},
                    {"role": "user", "content": "go"},
                ]
                mem.cancel_event = threading.Event()
                mem.cancel_event.set()
                agent = AgentLoop(registry=registry)
                tool_calls = [
                    {"id": "1", "name": "read_file", "arguments": {"path": "a.txt"}},
                ]
                events = list(
                    agent._execute_tool_calls_loop(mem, 1, None, tool_calls)
                )

        self.assertEqual(events[-1].type, "interrupted")
        self.assertFalse(any(e.type == "tool_call" for e in events))

    @patch("agent.loop.get_settings")
    @patch("agent.loop.LLMClient")
    @patch("agent.loop.build_agent_registry")
    def test_cancel_during_stream_emits_interrupted(
        self, mock_registry, mock_llm_cls, mock_settings
    ) -> None:
        from agent.llm import StreamChunk
        from agent.loop import AgentLoop

        settings = MagicMock()
        settings.llm_stream_enabled = True
        settings.session_checkpoint_steps = 0
        settings.paor_enabled = True
        settings.routing_enabled = False
        settings.rag_enabled = False
        settings.rag_auto_index = False
        settings.rag_auto_recall = False
        settings.memory_auto_recall = False
        settings.lessons_auto_recall = False
        settings.trace_enabled = False
        settings.max_steps = 15
        mock_settings.return_value = settings

        registry = MagicMock()
        registry.openai_schemas.return_value = []
        registry.list_tools.return_value = []
        mock_registry.return_value = registry

        mem = TaskMemory()
        mem.messages = [{"role": "system", "content": "sys"}, {"role": "user", "content": "go"}]
        mem.cancel_event = threading.Event()

        def stream(*_args, **_kwargs):
            mem.cancel_event.set()
            yield StreamChunk(text="partial")
            yield StreamChunk(
                done=True,
                final={"content": "done", "tool_calls": [], "usage": {}, "cost": 0},
            )

        llm = MagicMock()
        mock_llm_cls.return_value = llm
        llm.model = "gpt-4o-mini"
        llm.stream_complete.side_effect = stream

        events = list(AgentLoop().run_stream("go", memory=mem, resume=True))
        self.assertIn("interrupted", [e.type for e in events])


class TestScheduleCancel(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    @patch("agent.schedule.runner.append_run")
    @patch("agent.schedule.runner.update_job_status")
    @patch("agent.schedule.runner.save_session")
    @patch("agent.schedule.runner.create_session", return_value="sess-1")
    @patch("agent.schedule.runner.dispatch_push")
    @patch("agent.schedule.runner._run_agent_loop")
    @patch("agent.schedule.runner.is_job_running", return_value=False)
    @patch("agent.schedule.runner.get_settings")
    def test_timeout_sets_cancel_and_marks_failed(
        self,
        mock_settings,
        _running,
        mock_run_loop,
        _push,
        _create,
        _save,
        mock_update,
        _append,
    ) -> None:
        captured: dict[str, threading.Event] = {}

        def slow_loop(_agent, _prompt, memory) -> None:
            captured["event"] = memory.cancel_event
            if memory.cancel_event is not None:
                memory.cancel_event.wait(timeout=5)

        mock_run_loop.side_effect = slow_loop

        settings = MagicMock()
        settings.schedule_max_job_runtime = 0.01
        mock_settings.return_value = settings

        job = ScheduledJob(id="job1", name="Slow", cron="0 9 * * *", prompt="wait")
        result = run_scheduled_job(job)

        self.assertEqual(result.status, "failed")
        self.assertIn("timeout", result.error or "")
        self.assertIsNotNone(captured.get("event"))
        self.assertTrue(captured["event"].is_set())
        final_status_calls = [
            call for call in mock_update.call_args_list if call[1].get("status") == "failed"
        ]
        self.assertTrue(final_status_calls)


if __name__ == "__main__":
    unittest.main()
