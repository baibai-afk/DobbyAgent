import unittest
from unittest.mock import MagicMock, patch

from agent.memory import AgentEvent, TaskMemory
from agent.reasoning.observe import build_step_observation
from agent.reasoning.paor import run_post_act_paor
from agent.reasoning.plan import PlanNode
from agent.reasoning.reflect import ReflectionVerdict, assess_step
from agent.tools.base import ToolRegistry


class TestPaorCycle(unittest.TestCase):
    def test_post_act_emits_observe(self) -> None:
        mem = TaskMemory()
        mem.record_event(
            AgentEvent(
                type="tool_result",
                content="ok",
                metadata={"step": 1, "tool": "read_file", "success": True},
            )
        )
        events = list(
            run_post_act_paor(mem, 1, "goal", ToolRegistry(), MagicMock())
        )
        self.assertTrue(any(e.type == "observe" for e in events))
        self.assertTrue(mem.last_observation)

    def test_reflect_when_enabled(self) -> None:
        mem = TaskMemory()
        mem.record_event(
            AgentEvent(
                type="tool_result",
                content="fail",
                metadata={"step": 1, "tool": "run_command", "success": False},
            )
        )
        obs = build_step_observation(mem, 1)
        with patch("agent.reasoning.reflect.get_settings") as mock_settings:
            mock_settings.return_value.reflection_enabled = True
            mock_settings.return_value.reflection_llm_enabled = False
            mock_settings.return_value.replan_enabled = False
            mock_settings.return_value.replan_failure_threshold = 2
            verdict = assess_step(obs, mem, step=1)
        self.assertIsNotNone(verdict)
        assert verdict is not None
        self.assertIn("Reflection", verdict.summary)


if __name__ == "__main__":
    unittest.main()
