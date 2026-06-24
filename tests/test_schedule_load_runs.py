import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.schedule.models import JobRunResult, ScheduledJob
from agent.schedule.store import append_run, jobs_path, load_jobs, load_runs, save_jobs


class TestScheduleLoadRuns(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_load_runs_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.schedule.store.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                append_run(
                    JobRunResult(job_id="j1", status="ok", summary="done", finished_at=1.0)
                )
                append_run(
                    JobRunResult(job_id="j2", status="fail", summary="nope", finished_at=2.0)
                )
                all_runs = load_runs(limit=10)
                self.assertEqual(len(all_runs), 2)
                filtered = load_runs(job_id="j1")
                self.assertEqual(len(filtered), 1)
                self.assertEqual(filtered[0]["job_id"], "j1")

    def test_load_jobs_accepts_bare_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.schedule.store.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                path = jobs_path()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("[]", encoding="utf-8")
                self.assertEqual(load_jobs(), [])

    def test_load_jobs_object_format(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.schedule.store.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                job = ScheduledJob(id="j1", name="Daily", cron="0 8 * * *", prompt="p")
                save_jobs([job])
                loaded = load_jobs()
                self.assertEqual(len(loaded), 1)
                self.assertEqual(loaded[0].name, "Daily")


if __name__ == "__main__":
    unittest.main()
