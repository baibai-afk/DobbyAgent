import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.memory import TaskMemory
from agent.tools.browser_tools import BrowserNavigateTool, BrowserScreenshotTool


class TestBrowserTools(unittest.TestCase):
    def setUp(self):
        reset_settings()

    @patch("agent.tools.browser_tools.actions.navigate")
    @patch("agent.tools.browser_tools.resolve_session")
    @patch("agent.tools.browser_tools.get_settings")
    def test_navigate_success(self, mock_settings, mock_resolve, mock_navigate):
        settings = MagicMock()
        settings.browser_enabled = True
        mock_settings.return_value = settings

        session = MagicMock()
        mock_resolve.return_value = (session, "sess-1")
        mock_navigate.return_value = "Navigated to https://example.com"

        memory = TaskMemory()
        result = BrowserNavigateTool().run(url="https://example.com", memory=memory)

        self.assertTrue(result.success)
        self.assertIn("sess-1", result.output)
        mock_navigate.assert_called_once_with(session, "https://example.com", wait_until="domcontentloaded")

    @patch("agent.tools.browser_tools.actions.screenshot")
    @patch("agent.tools.browser_tools.resolve_session")
    @patch("agent.tools.browser_tools.get_settings")
    def test_screenshot_success(self, mock_settings, mock_resolve, mock_screenshot):
        settings = MagicMock()
        settings.browser_enabled = True
        mock_settings.return_value = settings

        session = MagicMock()
        mock_resolve.return_value = (session, "sess-2")
        saved = Path("/tmp/shot.png")
        mock_screenshot.return_value = saved

        result = BrowserScreenshotTool().run(memory=TaskMemory())

        self.assertTrue(result.success)
        self.assertIn("shot.png", result.output)
        mock_screenshot.assert_called_once_with(session, None, full_page=False)

    @patch("agent.tools.browser_tools.actions.screenshot")
    @patch("agent.tools.browser_tools.resolve_session")
    @patch("agent.tools.browser_tools.get_settings")
    def test_screenshot_full_page(self, mock_settings, mock_resolve, mock_screenshot):
        settings = MagicMock()
        settings.browser_enabled = True
        mock_settings.return_value = settings

        session = MagicMock()
        mock_resolve.return_value = (session, "sess-3")
        mock_screenshot.return_value = Path("/tmp/full.png")

        result = BrowserScreenshotTool().run(full_page=True, memory=TaskMemory())

        self.assertTrue(result.success)
        mock_screenshot.assert_called_once_with(session, None, full_page=True)

    @patch("agent.tools.browser_tools.get_settings")
    def test_disabled(self, mock_settings):
        settings = MagicMock()
        settings.browser_enabled = False
        mock_settings.return_value = settings

        result = BrowserNavigateTool().run(url="https://example.com")
        self.assertFalse(result.success)


if __name__ == "__main__":
    unittest.main()
