import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.cross_memory import memory_summary, read_memory, update_memory
from agent.prompts import build_system_prompt
from agent.tools.base import ToolRegistry


class TestCrossMemory(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_update_and_read_sections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.cross_memory.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_settings.return_value.memory_summary_max_chars = 500

                update_memory("Prefers pytest.", section="User", append=False)
                update_memory("Python agent project.", section="Project", append=False)

                self.assertIn("pytest", read_memory(section="User"))
                self.assertIn("agent project", read_memory(section="Project"))

                summary = memory_summary(max_chars=20)
                self.assertTrue(summary.endswith("...(truncated)"))

    def test_prompt_injection_when_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            memory_file = workspace / ".agent" / "MEMORY.md"
            memory_file.parent.mkdir(parents=True)
            memory_file.write_text("# Conventions\n\nUse type hints.\n", encoding="utf-8")

            with patch("agent.prompts.get_settings") as prompt_settings:
                prompt_settings.return_value.cross_memory_enabled = True
                prompt_settings.return_value.memory_summary_max_chars = 500
                prompt_settings.return_value.prompt_include_skill_bodies = False
                prompt_settings.return_value.resolve_workspace.return_value = workspace
                prompt_settings.return_value.multi_agent_enabled = False
                prompt_settings.return_value.web_search_enabled = False
                prompt_settings.return_value.browser_enabled = False
                prompt_settings.return_value.rag_enabled = False
                prompt_settings.return_value.schedule_timezone = "UTC"

                with patch("agent.cross_memory.get_settings", prompt_settings):
                    prompt = build_system_prompt(registry=ToolRegistry())
                    self.assertIn("Cross-session memory", prompt)
                    self.assertIn("type hints", prompt)


if __name__ == "__main__":
    unittest.main()
