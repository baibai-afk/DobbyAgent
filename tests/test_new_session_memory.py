
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.memory import TaskMemory
from agent.recall_context import build_recall_context
from agent.reasoning.lessons import lessons_summary


class TestNewSessionMemoryIsolation(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_lessons_summary_skips_unrelated_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            lessons = workspace / ".agent" / "LESSONS.md"
            lessons.parent.mkdir(parents=True)
            lessons.write_text(
                "# ToolFailure\n\n- (2026-01-01) Fixed auth bug in login.py\n",
                encoding="utf-8",
            )
            with patch("agent.reasoning.lessons.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_settings.return_value.lessons_max_chars = 500
                text = lessons_summary("write readme documentation")
                self.assertEqual(text, "")

    def test_new_session_skips_l2_recall_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            lessons = workspace / ".agent" / "LESSONS.md"
            lessons.parent.mkdir(parents=True)
            lessons.write_text(
                "# ToolFailure\n\n- (2026-01-01) Previous task lesson\n",
                encoding="utf-8",
            )
            mem = TaskMemory(session_id="abc123")
            mem.messages = [
                {"role": "system", "content": "sys"},
                {"role": "user", "content": "new unrelated question"},
            ]
            with patch("agent.recall_context.get_settings") as mock_settings:
                mock_settings.return_value.memory_tiered_recall_enabled = True
                mock_settings.return_value.memory_recall_new_sessions = False
                mock_settings.return_value.memory_auto_recall = False
                mock_settings.return_value.rag_auto_recall = False
                mock_settings.return_value.lessons_auto_recall = False
                mock_settings.return_value.cross_memory_enabled = False
                mock_settings.return_value.rag_enabled = False
                mock_settings.return_value.lessons_enabled = True
                mock_settings.return_value.memory_recall_max_chars = 800
                mock_settings.return_value.memory_l1_top_k = 6
                mock_settings.return_value.memory_l2_top_k = 8
                mock_settings.return_value.memory_link_expand_k = 0
                mock_settings.return_value.resolve_workspace.return_value = workspace

                text = build_recall_context(goal="new unrelated question", memory=mem, include_l2=False)
                self.assertEqual(text, "")


if __name__ == "__main__":
    unittest.main()
