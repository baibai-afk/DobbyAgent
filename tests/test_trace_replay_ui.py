import unittest

from agent.cli.tui.trace_replay_ui import format_trace_step


class TestTraceReplayUi(unittest.TestCase):
    def test_format_trace_step_empty(self) -> None:
        header, body = format_trace_step([], 0)
        self.assertEqual(header, "Step 0/0")
        self.assertIn("No events", body)

    def test_format_trace_step_single(self) -> None:
        events = [{"type": "thought", "content": "hello", "metadata": {"step": 1}}]
        header, body = format_trace_step(events, 0)
        self.assertEqual(header, "Step 1/1")
        self.assertIn("thought", body)
        self.assertIn("hello", body)

    def test_format_trace_step_clamps_index(self) -> None:
        events = [
            {"type": "thought", "content": "a", "metadata": {}},
            {"type": "final", "content": "b", "metadata": {}},
        ]
        header, body = format_trace_step(events, 99)
        self.assertEqual(header, "Step 2/2")
        self.assertIn("final", body)


if __name__ == "__main__":
    unittest.main()
