import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.reasoning.lessons import lessons_summary, read_lessons, record_lesson


class TestLessons(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_record_and_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.reasoning.lessons.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_settings.return_value.lessons_max_chars = 500
                record_lesson(
                    category="ToolFailure",
                    summary="Avoid chmod on Windows",
                    context="run_command failed",
                )
                text = read_lessons(category="ToolFailure")
                self.assertIn("chmod", text)

    def test_summary_truncation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            path = workspace / ".agent" / "LESSONS.md"
            path.parent.mkdir(parents=True)
            path.write_text("# ToolFailure\n\n" + "- " + "x" * 300 + "\n", encoding="utf-8")
            with patch("agent.reasoning.lessons.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_settings.return_value.lessons_max_chars = 80
                summary = lessons_summary("tool failure", max_chars=80)
                self.assertTrue(len(summary) <= 80 or summary.endswith("...(truncated)"))


if __name__ == "__main__":
    unittest.main()
