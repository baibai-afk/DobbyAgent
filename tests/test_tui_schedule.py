import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.schedule.models import ScheduledJob
from agent.cli.tui.schedule_ui import create_job_from_form, format_schedule_row


class TestScheduleUi(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_format_schedule_row(self) -> None:
        job = ScheduledJob(
            id="abc123def456",
            name="Daily report",
            cron="0 9 * * *",
            prompt="Do work",
            enabled=True,
            last_status="ok",
        )
        row = format_schedule_row(job)
        self.assertIn("Daily report", row)
        self.assertIn("abc123de", row)
        self.assertIn("[on]", row)

    def test_create_job_from_form_with_template(self) -> None:
        with patch("agent.cli.tui.schedule_ui.get_settings") as mock_settings:
            mock_settings.return_value.schedule_enabled = True
            mock_settings.return_value.resolve_workspace.return_value = self.root.resolve()
            with patch("agent.schedule.store.get_settings", mock_settings):
                job, error = create_job_from_form(
                    name="",
                    template="daily_report",
                )
        self.assertIsNone(error)
        self.assertIsNotNone(job)
        assert job is not None
        self.assertEqual(job.template, "daily_report")
        self.assertTrue((self.root / ".agent" / "schedules" / "jobs.json").exists())

    def test_create_job_requires_cron_or_template(self) -> None:
        with patch("agent.cli.tui.schedule_ui.get_settings") as mock_settings:
            mock_settings.return_value.schedule_enabled = True
            job, error = create_job_from_form(name="Test", prompt="Do something")
        self.assertIsNone(job)
        self.assertIn("cron", error or "")


if __name__ == "__main__":
    unittest.main()
