import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.memory import AgentEvent, TaskMemory
from agent.multi.runner import SubagentSpec, SubagentResult, format_spawn_output, run_subagent, run_subagents_parallel
from agent.tools.spawn_subagent import SpawnSubagentTool, SpawnSubagentsTool


class TestSpawnSubagent(unittest.TestCase):
    def setUp(self):
        reset_settings()

    @patch("agent.loop.AgentLoop")
    def test_run_subagent_returns_summary(self, mock_loop_cls):
        def fake_stream(goal, mem, resume=False):
            event = AgentEvent(type="final", content="Found 3 files")
            mem.record_event(event)
            yield event

        mock_loop = MagicMock()
        mock_loop.run_subagent_stream.side_effect = fake_stream
        mock_loop_cls.return_value = mock_loop

        parent = TaskMemory()
        result = run_subagent(
            task="Search for tests",
            role="explorer",
            parent_memory=parent,
        )
        self.assertTrue(result.success)
        self.assertIn("Found 3 files", result.summary)
        self.assertTrue(any(e.type == "subagent_start" for e in parent.events))
        self.assertTrue(any(e.type == "subagent_done" for e in parent.events))

    @patch("agent.loop.AgentLoop")
    def test_run_subagent_infers_summary_from_thought(self, mock_loop_cls):
        def fake_stream(goal, mem, resume=False):
            mem.record_event(AgentEvent(type="thought", content="Found loop.py at src/agent/loop.py"))
            yield AgentEvent(type="thought", content="Found loop.py at src/agent/loop.py")

        mock_loop = MagicMock()
        mock_loop.run_subagent_stream.side_effect = fake_stream
        mock_loop_cls.return_value = mock_loop

        parent = TaskMemory()
        result = run_subagent(task="Find loop.py", role="explorer", parent_memory=parent)
        self.assertTrue(result.success)
        self.assertIn("loop.py", result.summary)

    @patch("agent.loop.AgentLoop")
    def test_depth_limit_blocks_spawn(self, mock_loop_cls):
        parent = TaskMemory(subagent_depth=2)
        result = run_subagent(task="x", role="general", parent_memory=parent)
        self.assertFalse(result.success)
        mock_loop_cls.assert_not_called()

    @patch("agent.tools.spawn_subagent.run_subagent")
    def test_spawn_subagent_tool(self, mock_run):
        mock_run.return_value = MagicMock(
            role="coder",
            success=True,
            summary="Patched file",
            error=None,
        )
        tool = SpawnSubagentTool()
        memory = TaskMemory()
        result = tool.run(task="Fix bug", role="coder", memory=memory)
        self.assertTrue(result.success)
        self.assertIn("Patched file", result.output)

    @patch("agent.tools.spawn_subagent.run_subagents_parallel")
    def test_spawn_subagents_tool(self, mock_parallel):
        from agent.multi.runner import SubagentResult

        mock_parallel.return_value = [
            SubagentResult(role="explorer", task="a", success=True, summary="A"),
            SubagentResult(role="explorer", task="b", success=True, summary="B"),
        ]
        tool = SpawnSubagentsTool()
        memory = TaskMemory()
        result = tool.run(
            tasks=[
                {"task": "a", "role": "explorer"},
                {"task": "b", "role": "explorer"},
            ],
            memory=memory,
        )
        self.assertTrue(result.success)
        self.assertIn("A", result.output)
        self.assertIn("B", result.output)

    @patch("agent.multi.runner.ThreadPoolExecutor")
    @patch("agent.multi.runner._execute_subagent")
    def test_parallel_when_approval_required_no_coder_cli(self, mock_execute, mock_executor_cls):
        from agent.multi.runner import SubagentResult, SubagentRunBuffer
        from concurrent.futures import Future

        def fake_execute(**kwargs):
            task = kwargs["task"]
            result = SubagentResult(role="explorer", task=task, success=True, summary=task.upper())
            buffer = SubagentRunBuffer(role="explorer", task=task, depth=1)
            return result, buffer, TaskMemory(subagent_depth=1)

        mock_execute.side_effect = fake_execute

        def submit(fn, index, spec):
            fut: Future = Future()
            fut.set_result(fn(index, spec))
            return fut

        pool = mock_executor_cls.return_value.__enter__.return_value
        pool.submit.side_effect = submit

        with patch("agent.multi.runner.get_settings") as mock_settings:
            mock_settings.return_value.require_tool_approval = True
            mock_settings.return_value.subagent_max_parallel = 3
            mock_settings.return_value.multi_agent_bus_enabled = False
            results = run_subagents_parallel(
                [SubagentSpec(task="a"), SubagentSpec(task="b")],
                parent_memory=TaskMemory(),
            )
        self.assertEqual(len(results), 2)
        mock_executor_cls.assert_called_once()

    @patch("agent.tools.spawn_subagent.run_subagents_parallel")
    def test_spawn_subagents_batch_coder_approval_once(self, mock_parallel):
        from agent.tools.spawn_subagent import SpawnSubagentsTool

        approvals: list[tuple[str, dict]] = []

        def callback(name, args):
            approvals.append((name, args))
            return True

        mock_parallel.return_value = []
        tool = SpawnSubagentsTool()
        memory = TaskMemory()
        memory.approval_callback = callback
        with patch("agent.tools.spawn_subagent._needs_coder_cli_approval", return_value=True):
            with patch("agent.tools.spawn_subagent.get_settings") as mock_settings:
                mock_settings.return_value.multi_agent_enabled = True
                mock_settings.return_value.require_tool_approval = True
                result = tool.run(
                    tasks=[
                        {"task": "fix a", "role": "coder"},
                        {"task": "fix b", "role": "coder"},
                    ],
                    memory=memory,
                )
        self.assertTrue(result.success)
        self.assertEqual(len(approvals), 1)
        self.assertEqual(approvals[0][0], "spawn_subagents")
        self.assertEqual(len(approvals[0][1].get("coder_tasks", [])), 2)

    @patch("agent.loop.AgentLoop")
    def test_bus_attached_when_enabled(self, mock_loop_cls):
        def fake_stream(goal, mem, resume=False):
            yield AgentEvent(type="final", content="done")

        mock_loop_cls.return_value.run_subagent_stream.side_effect = fake_stream
        parent = TaskMemory()
        with patch("agent.multi.runner.get_settings") as mock_settings:
            mock_settings.return_value.subagent_max_depth = 2
            mock_settings.return_value.subagent_max_steps = 10
            mock_settings.return_value.tool_result_max_chars = 400
            mock_settings.return_value.multi_agent_bus_enabled = True
            mock_settings.return_value.trace_enabled = False
            run_subagent(task="t", role="explorer", parent_memory=parent)
        self.assertIsNotNone(parent.message_bus)
        self.assertIsNotNone(parent.recent_subagent_run)

    def test_format_spawn_output_with_handoff(self) -> None:
        handoff = {
            "status": "done",
            "summary": "Updated tests",
            "files_changed": ["tests/test_x.py"],
            "commands_run": ["pytest"],
            "artifacts": [],
            "blockers": [],
            "verify_suggestions": ["verify_project"],
        }
        results = [
            SubagentResult(
                role="coder",
                task="add tests",
                success=True,
                summary="Updated tests",
                handoff=handoff,
            )
        ]
        output = format_spawn_output(results, TaskMemory())
        self.assertIn("--- Handoff (JSON) ---", output)
        self.assertIn("tests/test_x.py", output)

    @patch("agent.loop.AgentLoop")
    def test_subagent_sink_no_duplicate_events(self, mock_loop_cls):
        def fake_stream(goal, mem, resume=False):
            event = AgentEvent(type="final", content="Done")
            mem.record_event(event)
            yield event

        mock_loop = MagicMock()
        mock_loop.run_subagent_stream.side_effect = fake_stream
        mock_loop_cls.return_value = mock_loop

        parent = TaskMemory()
        sink_events: list[AgentEvent] = []
        parent.subagent_event_sink = sink_events.append

        run_subagent(task="Search", role="explorer", parent_memory=parent)

        start_events = [e for e in parent.events if e.type == "subagent_start"]
        done_events = [e for e in parent.events if e.type == "subagent_done"]
        self.assertEqual(len(start_events), 1)
        self.assertEqual(len(done_events), 1)
        sink_lifecycle = [e for e in sink_events if e.type in {"subagent_start", "subagent_done"}]
        self.assertEqual(len(sink_lifecycle), 2)


if __name__ == "__main__":
    unittest.main()
