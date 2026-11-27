from __future__ import annotations

import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from agent.config import Settings, reset_settings
from agent.desktop import schedule_daemon as daemon_mod
from agent.schedule.models import JobRunResult


class TestScheduleDaemon(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        daemon_mod.stop_embedded_schedule_daemon()

    def tearDown(self) -> None:
        daemon_mod.stop_embedded_schedule_daemon()
        reset_settings()

    def test_skips_embed_when_disabled(self) -> None:
        # The assertion must stay inside the patch: schedule_daemon_status()
        # also calls _should_embed(), so asserting outside would test the real
        # implementation and silently depend on the runner being pytest.
        with patch.object(daemon_mod, "_should_embed", return_value=False):
            self.assertFalse(daemon_mod.start_embedded_schedule_daemon())
            self.assertEqual(daemon_mod.schedule_daemon_status(), "disabled")

    def test_pytest_env_disables_embed(self) -> None:
        # Explicitly control the env var instead of relying on the test runner
        # (unittest does not set PYTEST_CURRENT_TEST).
        settings = Settings(schedule_enabled=True, schedule_embed_in_desktop=True)
        with patch("agent.desktop.schedule_daemon.get_settings", return_value=settings):
            with patch.dict(os.environ, {"PYTEST_CURRENT_TEST": "tests/x.py::t (call)"}):
                self.assertFalse(daemon_mod._should_embed())
                self.assertEqual(daemon_mod.schedule_daemon_status(), "disabled")
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("PYTEST_CURRENT_TEST", None)
                self.assertTrue(daemon_mod._should_embed())

    def test_disabled_when_schedule_off(self) -> None:
        settings = Settings(schedule_enabled=False, schedule_embed_in_desktop=True)
        with patch("agent.desktop.schedule_daemon.get_settings", return_value=settings):
            self.assertFalse(daemon_mod.start_embedded_schedule_daemon())
            self.assertEqual(daemon_mod.schedule_daemon_status(), "disabled")

    def test_start_and_stop_embedded_daemon(self) -> None:
        settings = Settings(schedule_enabled=True, schedule_embed_in_desktop=True)
        mock_service = MagicMock()
        mock_service._scheduler.running = True
        hold = threading.Event()

        def fake_start(*, blocking: bool = True) -> None:
            mock_service._scheduler.running = True
            hold.wait(timeout=2.0)

        mock_service.start_daemon.side_effect = fake_start

        with patch("agent.desktop.schedule_daemon.get_settings", return_value=settings):
            with patch("agent.desktop.schedule_daemon._should_embed", return_value=True):
                with patch("agent.desktop.schedule_daemon.load_jobs", return_value=[]):
                    with patch(
                        "agent.desktop.schedule_daemon.ScheduleService",
                        return_value=mock_service,
                    ):
                        self.assertTrue(daemon_mod.start_embedded_schedule_daemon())
                        self.assertEqual(daemon_mod.schedule_daemon_status(), "running")
                        hold.set()
                        daemon_mod.stop_embedded_schedule_daemon()
                        mock_service.shutdown.assert_called_once()
                        self.assertEqual(daemon_mod.schedule_daemon_status(), "stopped")


class TestScheduleApi(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        from agent.desktop import chat as chat_mod

        chat_mod._runtimes.clear()

    def tearDown(self) -> None:
        reset_settings()

    def test_api_run_schedule_returns_run_result(self) -> None:
        from fastapi.testclient import TestClient

        from agent.desktop.api import create_app
        from agent.schedule.models import ScheduledJob

        job = ScheduledJob(
            id="job-1",
            name="Daily",
            cron="0 8 * * *",
            prompt="Say hello",
        )
        run_result = JobRunResult(
            job_id="job-1",
            status="success",
            summary="done",
            started_at=1.0,
            finished_at=2.0,
        )

        with patch("agent.desktop.routes_schedule.get_job", return_value=job):
            with patch(
                "agent.desktop.routes_schedule.run_once",
                return_value=run_result,
            ) as mock_run:
                with TestClient(create_app()) as client:
                    res = client.post("/api/schedules/job-1/run")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["summary"], "done")
        mock_run.assert_called_once_with("job-1")

    def test_health_includes_schedule_daemon_status(self) -> None:
        from fastapi.testclient import TestClient

        from agent.desktop.api import create_app

        with patch(
            "agent.desktop.api.schedule_daemon_status",
            return_value="disabled",
        ):
            with TestClient(create_app()) as client:
                res = client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["schedule_daemon"], "disabled")


if __name__ == "__main__":
    unittest.main()
