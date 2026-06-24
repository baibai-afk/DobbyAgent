import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.tools.web_search import WebSearchTool


class TestWebSearch(unittest.TestCase):
    def setUp(self):
        reset_settings()

    @patch("agent.tools.web_search.search_web")
    @patch("agent.tools.web_search.get_settings")
    def test_search_returns_results(self, mock_settings, mock_search):
        settings = MagicMock()
        settings.web_search_enabled = True
        settings.web_search_max_results = 5
        settings.web_extract_max_chars = 4000
        mock_settings.return_value = settings

        mock_search.return_value = [
            {"title": "Example", "href": "https://example.com", "body": "Snippet text"},
        ]

        result = WebSearchTool().run(query="python agent")

        self.assertTrue(result.success)
        self.assertIn("Example", result.output)
        self.assertIn("https://example.com", result.output)

    @patch("agent.tools.web_search.get_settings")
    def test_disabled(self, mock_settings):
        settings = MagicMock()
        settings.web_search_enabled = False
        mock_settings.return_value = settings

        result = WebSearchTool().run(query="test")
        self.assertFalse(result.success)
        self.assertIn("disabled", result.output.lower())

    @patch("agent.tools.web_search.search_web")
    @patch("agent.tools.web_search.get_settings")
    def test_search_failure_message(self, mock_settings, mock_search):
        settings = MagicMock()
        settings.web_search_enabled = True
        settings.web_search_max_results = 5
        mock_settings.return_value = settings
        mock_search.side_effect = RuntimeError("bing: timeout")

        result = WebSearchTool().run(query="test")
        self.assertFalse(result.success)
        self.assertIn("bing", result.output)


if __name__ == "__main__":
    unittest.main()
