import unittest
from unittest.mock import patch

from agent.config import reset_settings
from agent.tools.browser_tools import BrowserNavigateTool
from agent.tools.extract_page import ExtractPageTool


class TestExtractPageSsrf(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    @patch("agent.tools.extract_page.get_settings")
    def test_blocks_loopback(self, mock_settings) -> None:
        mock_settings.return_value.http_block_private_hosts = True
        mock_settings.return_value.http_allowed_hosts = ""
        result = ExtractPageTool().run(url="http://127.0.0.1/admin")
        self.assertFalse(result.success)

    @patch("agent.tools.browser_tools.get_settings")
    def test_browser_navigate_blocks_loopback(self, mock_settings) -> None:
        mock_settings.return_value.browser_enabled = True
        mock_settings.return_value.http_block_private_hosts = True
        mock_settings.return_value.http_allowed_hosts = ""
        result = BrowserNavigateTool().run(url="http://127.0.0.1/admin")
        self.assertFalse(result.success)


if __name__ == "__main__":
    unittest.main()
