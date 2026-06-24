import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.memory import AgentEvent, TaskMemory
from agent.multi.runner import _execute_subagent
from agent.trace.store import list_child_runs, load_run, load_run_events, start_run_trace


class TestTraceSubagent(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_start_run_trace_subagent_meta(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.trace.store.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace

                parent_id = start_run_trace(session_id="s1", goal="parent", model="m", kind="main")
                child_id = start_run_trace(
                    session_id="s1",
                    goal="child task",
                    model="m",
                    parent_run_id=parent_id,
                    role="researcher",
                    depth=1,
                    kind="subagent",
                )

                meta = load_run(child_id)
                assert meta is not None
                self.assertEqual(meta["kind"], "subagent")
                self.assertEqual(meta["parent_run_id"], parent_id)
                self.assertEqual(meta["role"], "researcher")
                self.assertEqual(meta["depth"], 1)

                children = list_child_runs(parent_id)
                self.assertEqual(len(children), 1)
                self.assertEqual(children[0]["run_id"], child_id)

    def test_execute_subagent_writes_trace_events(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.trace.store.get_settings") as trace_settings:
                trace_settings.return_value.resolve_workspace.return_value = workspace
                trace_settings.return_value.trace_enabled = True
                trace_settings.return_value.subagent_max_depth = 3
                trace_settings.return_value.subagent_max_steps = 2
                trace_settings.return_value.default_model = "gpt-4o-mini"
                trace_settings.return_value.multi_agent_bus_enabled = False
                trace_settings.return_value.tool_result_max_chars = 8000

                parent = TaskMemory(session_id="s1")
                parent.trace_run_id = start_run_trace(
                    session_id="s1",
                    goal="parent goal",
                    model="gpt-4o-mini",
                    kind="main",
                )

                mock_loop = MagicMock()

                from agent.trace.store import write_run_event

                def fake_stream(goal, memory, *, resume=False):
                    event = AgentEvent(type="thought", content="working", metadata={"step": 1})
                    if memory.trace_run_id:
                        write_run_event(memory.trace_run_id, event)
                    yield event
                    memory.record_event(AgentEvent(type="final", content="done", metadata={}))

                mock_loop.run_subagent_stream.side_effect = fake_stream

                with patch("agent.multi.runner.get_settings") as runner_settings:
                    runner_settings.return_value = trace_settings.return_value
                    with patch("agent.multi.runner.build_subagent_registry", return_value=MagicMock()):
                        with patch("agent.multi.runner.build_role_system_prompt", return_value="sys"):
                            with patch("agent.loop.AgentLoop", return_value=mock_loop):
                                result, _buffer, sub_mem = _execute_subagent(
                                    task="sub task",
                                    role="researcher",
                                    parent_memory=parent,
                                )

                self.assertIsNotNone(result.run_id)
                child_meta = load_run(result.run_id)
                assert child_meta is not None
                self.assertEqual(child_meta["kind"], "subagent")
                self.assertEqual(child_meta["parent_run_id"], parent.trace_run_id)
                events = load_run_events(result.run_id)
                self.assertEqual(len(events), 1)
                self.assertEqual(events[0]["type"], "thought")
                self.assertEqual(sub_mem.trace_run_id, result.run_id)


if __name__ == "__main__":
    unittest.main()
