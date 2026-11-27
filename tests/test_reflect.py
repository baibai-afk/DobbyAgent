import unittest
from unittest.mock import patch

from agent.config import reset_settings
from agent.memory import AgentEvent, TaskMemory
from agent.reasoning.reflect import build_reflection_prompt, step_failures
from agent.task_complexity import TaskExecutionProfile


class TestReflect(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_build_reflection_on_failures(self) -> None:
        with patch("agent.reasoning.reflect.get_settings") as mock_settings:
            mock_settings.return_value.reflection_enabled = True
            mem = TaskMemory()
            mem.execution_profile = TaskExecutionProfile(
                score=1,
                level="moderate",
                reasons=("failures",),
                reflection_enabled=True,
            )
            mem.record_event(
                AgentEvent(
                    type="tool_result",
                    content="permission denied",
                    metadata={"step": 1, "tool": "run_command", "success": False},
                )
            )
            failures = step_failures(mem, 1)
            prompt = build_reflection_prompt(step=1, failures=failures, mem=mem)
            assert prompt is not None
            self.assertIn("run_command", prompt)

    def test_reflection_disabled(self) -> None:
        with patch("agent.reasoning.reflect.get_settings") as mock_settings:
            mock_settings.return_value.reflection_enabled = False
            prompt = build_reflection_prompt(step=1, failures=["x"])
            self.assertIsNone(prompt)


if __name__ == "__main__":
    unittest.main()
