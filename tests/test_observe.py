import unittest

from agent.memory import AgentEvent, TaskMemory
from agent.reasoning.observe import build_step_observation, format_observation_event


class TestObserve(unittest.TestCase):
    def test_mixed_tool_results(self) -> None:
        mem = TaskMemory()
        mem.record_event(
            AgentEvent(
                type="tool_call",
                content="read_file",
                metadata={"step": 2, "tool": "read_file"},
            )
        )
        mem.record_event(
            AgentEvent(
                type="tool_result",
                content="file contents",
                metadata={"step": 2, "tool": "read_file", "success": True},
            )
        )
        mem.record_event(
            AgentEvent(
                type="tool_result",
                content="denied",
                metadata={"step": 2, "tool": "run_command", "success": False},
            )
        )
        obs = build_step_observation(mem, 2)
        self.assertEqual(obs.successes, 1)
        self.assertEqual(obs.failures, 1)
        self.assertIn("read_file", obs.tool_names)
        event_text = format_observation_event(obs)
        self.assertIn("1 succeeded", event_text)
        self.assertIn("1 failed", event_text)

    def test_thought_only_step(self) -> None:
        mem = TaskMemory()
        mem.record_event(
            AgentEvent(
                type="thought",
                content="Thinking...",
                metadata={"step": 1},
            )
        )
        obs = build_step_observation(mem, 1)
        self.assertTrue(obs.thought_only)
        self.assertIn("thought only", format_observation_event(obs))

    def test_observation_event_is_localized(self) -> None:
        mem = TaskMemory()
        mem.record_event(
            AgentEvent(
                type="tool_call",
                content="list_skills",
                metadata={"step": 4, "tool": "list_skills"},
            )
        )
        mem.record_event(
            AgentEvent(
                type="tool_result",
                content="ok",
                metadata={"step": 4, "tool": "list_skills", "success": True},
            )
        )
        obs = build_step_observation(mem, 4)
        zh = format_observation_event(obs, "zh")
        self.assertIn("第 4 步", zh)
        self.assertIn("list_skills", zh)
        self.assertNotIn("succeeded", zh)


if __name__ == "__main__":
    unittest.main()
