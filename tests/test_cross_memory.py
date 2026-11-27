import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.cross_memory import memory_summary, read_memory, recall_cross_memory, update_memory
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

    def test_ensure_memory_file_creates_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.cross_memory.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                from agent.cross_memory import ensure_memory_file

                path = ensure_memory_file()
                self.assertTrue(path.is_file())
                text = path.read_text(encoding="utf-8")
                self.assertIn("# User", text)
                self.assertIn("# Project", text)

    def test_index_memory_file_creates_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.kb.store.get_settings") as mock_settings, patch(
                "agent.cross_memory.get_settings"
            ) as mock_cross_settings, patch("agent.kb.store.index_file") as mock_index:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_cross_settings.return_value.resolve_workspace.return_value = workspace
                from agent.kb.store import index_memory_file

                rel = index_memory_file()
                self.assertEqual(rel.replace("\\", "/"), ".agent/MEMORY.md")
                self.assertTrue((workspace / ".agent" / "MEMORY.md").is_file())
                mock_index.assert_called_once()
                call_args = mock_index.call_args
                self.assertEqual(call_args.args[0].replace("\\", "/"), ".agent/MEMORY.md")
                self.assertEqual(call_args.kwargs.get("collection"), "memory")

    def test_recall_cross_memory_fallback_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.cross_memory.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_settings.return_value.memory_summary_max_chars = 500

                update_memory("Long project notes about deployment.", section="Project", append=False)

                result = recall_cross_memory("unrelated query", max_fallback_chars=30)
                self.assertTrue(result)
                self.assertLessEqual(len(result), 30)


if __name__ == "__main__":
    unittest.main()
