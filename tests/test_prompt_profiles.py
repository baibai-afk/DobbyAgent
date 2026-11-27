import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.prompts import build_system_prompt
from agent.prompts.profiles import (
    init_starter_profiles,
    install_prompt_profile,
    list_prompt_profiles,
    profile_overlay,
    resolve_active_profile,
)
from agent.prompts.profiles import PromptProfile
from agent.tools.base import ToolRegistry


class TestPromptProfiles(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_init_starter_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.prompts.profiles.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                created = init_starter_profiles()
                self.assertEqual(len(created), 4)
                names = {p["name"] for p in list_prompt_profiles()}
                self.assertIn("analyst", names)
                self.assertIn("coder", names)

    def test_profile_overlay_in_system_prompt(self) -> None:
        profile = PromptProfile(
            name="analyst",
            persona="You are a meticulous analyst.",
        )
        with patch("agent.prompts.get_settings") as mock_settings:
            mock_settings.return_value.resolve_workspace.return_value = Path("/tmp")
            mock_settings.return_value.multi_agent_enabled = False
            mock_settings.return_value.web_search_enabled = False
            mock_settings.return_value.browser_enabled = False
            mock_settings.return_value.cross_memory_enabled = False
            mock_settings.return_value.kb_qna_enabled = False
            mock_settings.return_value.rag_enabled = False
            mock_settings.return_value.kb_enabled = False
            mock_settings.return_value.ingest_enabled = False
            mock_settings.return_value.dag_planning_enabled = False
            mock_settings.return_value.math_tools_enabled = False
            mock_settings.return_value.sqlite_tools_enabled = False
            mock_settings.return_value.output_format = "markdown"
            mock_settings.return_value.output_format_strict = False
            mock_settings.return_value.schedule_timezone = "UTC"
            with patch("agent.prompts.resolve_active_profile", return_value=profile):
                prompt = build_system_prompt(registry=ToolRegistry(), prompt_profile="analyst")
        self.assertIn("meticulous analyst", prompt)

    def test_install_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            source = workspace / "custom"
            source.mkdir()
            (source / "profile.json").write_text(
                json.dumps({"name": "custom", "description": "Test", "persona": "Custom persona"}),
                encoding="utf-8",
            )
            with patch("agent.prompts.profiles.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_settings.return_value.prompt_profiles_enabled = True
                mock_settings.return_value.prompt_profile = "default"
                name = install_prompt_profile(source)
                self.assertEqual(name, "custom")
                overlay = profile_overlay(resolve_active_profile(override="custom"))
                self.assertIn("Custom persona", overlay)


if __name__ == "__main__":
    unittest.main()
