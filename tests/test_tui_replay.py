import unittest

from agent.memory import AgentEvent, TaskMemory
from agent.cli.tui.replay import interleave_turns, stats_from_memory


class TestTuiReplay(unittest.TestCase):
    def test_stats_from_usage_events(self):
        memory = TaskMemory()
        memory.events = [
            AgentEvent(
                type="usage",
                content="",
                metadata={"prompt_tokens": 100, "completion_tokens": 50, "cost": 0.01},
            ),
            AgentEvent(
                type="usage",
                content="",
                metadata={"prompt_tokens": 20, "completion_tokens": 10, "cost": 0.002},
            ),
        ]
        stats = stats_from_memory(memory)
        self.assertEqual(stats.total_tokens, 180)
        self.assertAlmostEqual(stats.total_cost, 0.012)

    def test_interleave_turns_order(self):
        memory = TaskMemory(
            messages=[
                {"role": "user", "content": "hello"},
                {"role": "assistant", "content": "done"},
            ],
            events=[
                AgentEvent(type="thought", content="thinking", metadata={}),
                AgentEvent(type="tool_call", content="read_file", metadata={"arguments": {"path": "a.txt"}}),
                AgentEvent(type="tool_result", content="ok", metadata={"success": True}),
                AgentEvent(type="final", content="All done", metadata={}),
                AgentEvent(
                    type="usage",
                    content="",
                    metadata={"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.0},
                ),
            ],
        )
        lines = interleave_turns(memory, model="gpt-4o-mini")
        self.assertEqual(len(lines), 5)
        self.assertIn("hello", str(lines[0]))
        self.assertIn("thinking", str(lines[1]))
        self.assertIn("a.txt", str(lines[2]))
        self.assertIn("All done", str(lines[4]))


if __name__ == "__main__":
    unittest.main()
