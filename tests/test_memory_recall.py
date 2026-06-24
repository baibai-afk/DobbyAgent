import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.memory import TaskMemory
from agent.recall_context import build_recall_context


class TestMemoryRecall(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_cross_memory_recall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            memory_file = workspace / ".agent" / "MEMORY.md"
            memory_file.parent.mkdir(parents=True)
            memory_file.write_text(
                "# User\n\nLikes Python.\n\n# Project\n\nTask agent.\n",
                encoding="utf-8",
            )
            with patch("agent.recall_context.get_settings") as mock_settings, patch(
                "agent.cross_memory.get_settings"
            ) as mock_cross_settings:
                mock_settings.return_value.cross_memory_enabled = True
                mock_settings.return_value.memory_auto_recall = True
                mock_settings.return_value.rag_auto_recall = False
                mock_settings.return_value.memory_tiered_recall_enabled = False
                mock_settings.return_value.memory_recall_max_chars = 800
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_cross_settings.return_value.resolve_workspace.return_value = workspace
                mock_cross_settings.return_value.memory_summary_max_chars = 500

                text = build_recall_context(goal="project task", memory=TaskMemory())
                self.assertIn("Recalled memory", text)
                self.assertIn("Task agent", text)

    @patch("agent.recall_context._recall_rag", return_value="Recalled documents:\n- notes.md")
    def test_rag_recall(self, _mock: object) -> None:
        with patch("agent.recall_context.get_settings") as mock_settings:
            mock_settings.return_value.cross_memory_enabled = False
            mock_settings.return_value.memory_auto_recall = False
            mock_settings.return_value.rag_enabled = True
            mock_settings.return_value.rag_auto_recall = True
            mock_settings.return_value.memory_tiered_recall_enabled = False
            mock_settings.return_value.memory_recall_max_chars = 800

            text = build_recall_context(goal="documentation", memory=TaskMemory())
            self.assertIn("Recalled documents", text)

    def test_truncation(self) -> None:
        with patch("agent.recall_context.get_settings") as mock_settings:
            mock_settings.return_value.cross_memory_enabled = False
            mock_settings.return_value.memory_auto_recall = False
            mock_settings.return_value.rag_enabled = True
            mock_settings.return_value.rag_auto_recall = True
            mock_settings.return_value.memory_tiered_recall_enabled = False
            mock_settings.return_value.memory_recall_max_chars = 40

            with patch(
                "agent.recall_context._recall_rag",
                return_value="Recalled documents:\n" + ("x" * 200),
            ):
                text = build_recall_context(goal="q", memory=TaskMemory())
                self.assertTrue(text.endswith("...(truncated)") or len(text) <= 40)


if __name__ == "__main__":
    unittest.main()
