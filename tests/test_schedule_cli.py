import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.schedule.parser import resolve_cron
from agent.schedule.store import create_job_id, load_jobs, upsert_job
from agent.schedule.models import ScheduledJob
from agent.schedule.templates import default_job_name, resolve_prompt


class TestScheduleCliHelpers(unittest.TestCase):
    def setUp(self):
        reset_settings()

    def test_create_job_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.schedule.store.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                job = ScheduledJob(
                    id=create_job_id(),
                    name=default_job_name("daily_report", None),
                    cron=resolve_cron("daily_9am"),
                    prompt=resolve_prompt("daily_report", None),
                    template="daily_report",
                )
                upsert_job(job)
                jobs = load_jobs()
            self.assertEqual(len(jobs), 1)
            self.assertEqual(jobs[0].template, "daily_report")


if __name__ == "__main__":
    unittest.main()
