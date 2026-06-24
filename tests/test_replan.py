import unittest
from unittest.mock import patch

from agent.memory import AgentEvent, TaskMemory
from agent.reasoning.observe import build_step_observation
from agent.reasoning.plan import PlanNode
from agent.reasoning.reflect import ReflectionVerdict, assess_step
from agent.reasoning.replan import replan_incremental


class TestReplan(unittest.TestCase):
    def test_incremental_skips_active_and_adds_node(self) -> None:
        mem = TaskMemory()
        mem.plan_nodes = [
            PlanNode(id="n1", task="first", status="done"),
            PlanNode(id="n2", task="blocked", status="active"),
        ]
        obs = build_step_observation(mem, 2)
        obs.failure_summaries = ["run_command: denied"]
        verdict = ReflectionVerdict(
            action="replan_incremental",
            summary="try another way",
            reason="failures",
        )
        with patch("agent.reasoning.replan.get_settings") as mock_settings:
            mock_settings.return_value.replan_enabled = True
            mock_settings.return_value.replan_max_count = 3
            result = replan_incremental(mem, verdict, obs)
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result.mode, "incremental")
        self.assertEqual(mem.plan_nodes[1].status, "skipped")
        self.assertTrue(any(node.id.startswith("r") for node in mem.plan_nodes[2:]))

    def test_replan_disabled(self) -> None:
        mem = TaskMemory()
        mem.subtasks = ["a", "b"]
        obs = build_step_observation(mem, 1)
        verdict = ReflectionVerdict(action="replan_incremental", summary="x")
        with patch("agent.reasoning.replan.get_settings") as mock_settings:
            mock_settings.return_value.replan_enabled = False
            result = replan_incremental(mem, verdict, obs)
        self.assertIsNone(result)


class TestReflectExtended(unittest.TestCase):
    def test_consecutive_failures_trigger_replan(self) -> None:
        mem = TaskMemory()
        for step in (1, 2):
            mem.record_event(
                AgentEvent(
                    type="tool_result",
                    content="err",
                    metadata={"step": step, "tool": "run_python", "success": False},
                )
            )
        obs = build_step_observation(mem, 2)
        with patch("agent.reasoning.reflect.get_settings") as mock_settings:
            mock_settings.return_value.reflection_enabled = True
            mock_settings.return_value.reflection_llm_enabled = False
            mock_settings.return_value.replan_enabled = True
            mock_settings.return_value.replan_failure_threshold = 2
            verdict = assess_step(obs, mem, step=2)
        self.assertIsNotNone(verdict)
        assert verdict is not None
        self.assertEqual(verdict.action, "replan_incremental")


if __name__ == "__main__":
    unittest.main()
