import unittest

from agent.memory import AgentEvent
from agent.cli.tui.renderer import (
    format_header_stats,
    render_event,
    render_user_message,
)


class TestTuiRenderer(unittest.TestCase):
    def test_user_message_block(self):
        text = render_user_message("Find the homepage button")
        self.assertIn("Find the homepage button", str(text))

    def test_tool_call_read(self):
        event = AgentEvent(
            type="tool_call",
            content="read_file",
            metadata={"arguments": {"path": "src/main.py"}},
        )
        rendered = str(render_event(event))
        self.assertIn("→ Read", rendered)
        self.assertIn("src/main.py", rendered)

    def test_tool_call_glob(self):
        event = AgentEvent(
            type="tool_call",
            content="search_files",
            metadata={"arguments": {"pattern": "**/*.tsx"}},
        )
        rendered = str(render_event(event))
        self.assertIn("* Glob", rendered)
        self.assertIn("**/*.tsx", rendered)

    def test_status_tilde(self):
        event = AgentEvent(type="status", content="Asking questions...", metadata={})
        rendered = str(render_event(event))
        self.assertIn("~ Asking questions...", rendered)

    def test_header_stats(self):
        stats = format_header_stats(39413, 0.29, "gpt-4o-mini")
        self.assertIn("39,413", stats)
        self.assertIn("$0.29", stats)
        self.assertIn("%", stats)

    def test_browser_screenshot_result_shows_path(self):
        event = AgentEvent(
            type="tool_result",
            content="Screenshot saved: /tmp/shot.png\nSession: abc",
            metadata={"tool": "browser_screenshot", "success": True},
        )
        rendered = str(render_event(event))
        self.assertIn("shot.png", rendered)


if __name__ == "__main__":
    unittest.main()
