import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from agent.prompts import (
    _cached_capability_sections,
    build_system_prompt,
    clear_prompt_section_cache,
)


class TestPromptCache(unittest.TestCase):
    def setUp(self) -> None:
        clear_prompt_section_cache()

    @patch("agent.prompts.get_settings")
    def test_capability_sections_cached(self, mock_settings: MagicMock) -> None:
        mock_settings.return_value.schedule_timezone = "UTC"
        mock_settings.return_value.output_format = ""
        mock_settings.return_value.output_format_strict = False
        mock_settings.return_value.multi_agent_enabled = False
        mock_settings.return_value.multi_agent_bus_enabled = False
        mock_settings.return_value.multi_agent_arbitration_enabled = False
        mock_settings.return_value.web_search_enabled = False
        mock_settings.return_value.browser_enabled = False
        mock_settings.return_value.kb_qna_enabled = False
        mock_settings.return_value.rag_enabled = False
        mock_settings.return_value.kb_enabled = False
        mock_settings.return_value.ingest_enabled = False
        mock_settings.return_value.math_tools_enabled = False
        mock_settings.return_value.sqlite_tools_enabled = False
        mock_settings.return_value.dag_planning_enabled = False
        mock_settings.return_value.resolve_workspace.return_value = Path("/tmp/ws")

        clear_prompt_section_cache()
        build_system_prompt()
        first = _cached_capability_sections.cache_info().hits
        build_system_prompt()
        second = _cached_capability_sections.cache_info().hits
        self.assertGreater(second, first)


if __name__ == "__main__":
    unittest.main()
