import unittest
from unittest.mock import patch

from agent.tools.fact_check import FactCheckTool


class TestFactCheck(unittest.TestCase):
    @patch("agent.tools.fact_check.LLMClient")
    @patch("agent.tools.fact_check.search_web")
    def test_fact_check_verdicts(self, mock_search, mock_client_cls) -> None:
        mock_search.return_value = [
            {"title": "Docs", "url": "https://example.com", "snippet": "Python 3.12 released"}
        ]
        client = mock_client_cls.return_value
        client.complete.return_value = {
            "content": (
                '{"results":[{"claim":"Python 3.12 exists","verdict":"supported",'
                '"sources":["https://example.com"],"note":"matches snippet"}]}'
            )
        }

        with patch("agent.tools.fact_check.get_settings") as mock_settings:
            mock_settings.return_value.web_search_enabled = True
            mock_settings.return_value.web_search_max_results = 3
            mock_settings.return_value.web_search_backends = "duckduckgo"
            mock_settings.return_value.web_search_timeout = 10
            mock_settings.return_value.web_search_retries = 1
            mock_settings.return_value.web_search_region = "wt-wt"
            mock_settings.return_value.default_model = "gpt-4o-mini"
            result = FactCheckTool().run(claims=["Python 3.12 exists"])

        self.assertTrue(result.success)
        self.assertIn("supported", result.output)


if __name__ == "__main__":
    unittest.main()
