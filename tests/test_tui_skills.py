import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.cli.tui.schedule_ui import schedule_table_row
from agent.cli.tui.skills_ui import format_skill_row, init_skill, load_skill_rows


class TestTuiSkills(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_format_skill_row(self) -> None:
        row = {"name": "demo", "source": "workspace", "description": "Demo skill", "path": "/x"}
        self.assertIn("demo", format_skill_row(row))
        self.assertIn("Demo skill", format_skill_row(row))

    def test_init_skill_requires_name(self) -> None:
        path, error = init_skill("", "desc")
        self.assertIsNone(path)
        self.assertEqual(error, "Enter a skill name.")

    @patch("agent.cli.tui.skills_ui.get_skill_registry")
    def test_load_skill_rows_sorted(self, mock_registry) -> None:
        skill_b = type("S", (), {"name": "b", "source": "w", "description": "B", "path": Path("/b")})()
        skill_a = type("S", (), {"name": "a", "source": "w", "description": "A", "path": Path("/a")})()
        mock_registry.return_value.list.return_value = [skill_b, skill_a]
        rows = load_skill_rows()
        self.assertEqual([row["name"] for row in rows], ["a", "b"])


class TestScheduleTableRow(unittest.TestCase):
    def test_enabled_and_disabled_prefix(self) -> None:
        from agent.schedule.models import ScheduledJob

        enabled = ScheduledJob(id="id1", name="Daily", cron="0 8 * * *", prompt="p", enabled=True)
        disabled = ScheduledJob(id="id2", name="Weekly", cron="0 9 * * 1", prompt="p", enabled=False)
        self.assertTrue(schedule_table_row(enabled)[0].startswith("✓"))
        self.assertTrue(schedule_table_row(disabled)[0].startswith("·"))
        self.assertEqual(schedule_table_row(enabled)[1], "0 8 * * *")


if __name__ == "__main__":
    unittest.main()
