import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.tools.extract_page import ExtractPageTool


class TestExtractPage(unittest.TestCase):
    def setUp(self):
        reset_settings()

    @patch("agent.tools.extract_page.extract_page_content")
    @patch("agent.tools.extract_page.get_settings")
    def test_extract_success(self, mock_settings, mock_extract):
        settings = MagicMock()
        settings.web_search_timeout = 25
        settings.web_extract_max_chars = 4000
        mock_settings.return_value = settings
        mock_extract.return_value = ("Test Page", "Main article text")

        result = ExtractPageTool().run(url="https://example.com/article")

        self.assertTrue(result.success)
        self.assertIn("Test Page", result.output)
        self.assertIn("Main article text", result.output)

    @patch("agent.tools.extract_page.extract_page_content")
    @patch("agent.tools.extract_page.get_settings")
    def test_extract_failure(self, mock_settings, mock_extract):
        settings = MagicMock()
        settings.web_search_timeout = 25
        mock_settings.return_value = settings
        mock_extract.side_effect = RuntimeError("httpx: timeout")

        result = ExtractPageTool().run(url="https://example.com/missing")

        self.assertFalse(result.success)
        self.assertIn("browser_navigate", result.output)


if __name__ == "__main__":
    unittest.main()
