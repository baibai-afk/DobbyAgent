import unittest
from unittest.mock import MagicMock, patch

from agent.memory import AgentEvent, TaskMemory
from agent.reasoning.observe import build_step_observation
from agent.reasoning.paor import run_post_act_paor
from agent.reasoning.plan import PlanNode
from agent.reasoning.reflect import ReflectionVerdict, assess_step
from agent.tools.base import ToolRegistry


class TestPaorCycle(unittest.TestCase):
    def _enabled_settings(self) -> MagicMock:
        settings = MagicMock()
        settings.paor_enabled = True
        settings.reflection_enabled = True
        settings.reflection_llm_enabled = False
        settings.replan_enabled = False
        settings.replan_failure_threshold = 2
        settings.tool_result_max_chars = 2000
        return settings

    @patch("agent.reasoning.paor.get_settings")
    @patch("agent.config.get_settings")
    def test_post_act_emits_observe(self, mock_config_settings, mock_paor_settings) -> None:
        # PAOR is opt-in (config default False), so the cycle must be enabled explicitly.
        mock_paor_settings.return_value = self._enabled_settings()
        mock_config_settings.return_value = self._enabled_settings()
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

    @patch("agent.reasoning.reflect.get_settings")
    @patch("agent.config.get_settings")
    def test_reflect_when_enabled(self, mock_config_settings, mock_reflect_settings) -> None:
        settings = self._enabled_settings()
        # assess_step gates on effective_bool(), which resolves via agent.config.
        mock_reflect_settings.return_value = settings
        mock_config_settings.return_value = settings
        mem = TaskMemory()
        mem.record_event(
            AgentEvent(
                type="tool_result",
                content="fail",
                metadata={"step": 1, "tool": "run_command", "success": False},
            )
        )
        obs = build_step_observation(mem, 1)
        verdict = assess_step(obs, mem, step=1)
        self.assertIsNotNone(verdict)
        assert verdict is not None
        self.assertIn("Reflection", verdict.summary)


if __name__ == "__main__":
    unittest.main()
