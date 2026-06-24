import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.memory import AgentEvent
from agent.push.models import PushResult
from agent.schedule.models import ScheduledJob
from agent.schedule.runner import run_scheduled_job


class TestScheduleRunner(unittest.TestCase):
    def setUp(self):
        reset_settings()

    @patch("agent.schedule.runner.append_run")
    @patch("agent.schedule.runner.update_job_status")
    @patch("agent.schedule.runner.save_session")
    @patch("agent.schedule.runner.create_session", return_value="sess-1")
    @patch("agent.schedule.runner.dispatch_push")
    @patch("agent.schedule.runner.AgentLoop")
    @patch("agent.schedule.runner.is_job_running", return_value=False)
    @patch("agent.schedule.runner.get_settings")
    def test_run_scheduled_job_success(
        self,
        mock_settings,
        _running,
        mock_loop_cls,
        mock_push,
        _create,
        _save,
        _update,
        _append,
    ):
        def fake_stream(goal, memory, resume=False):
            memory.record_event(AgentEvent(type="final", content="Report done"))
            yield AgentEvent(type="final", content="Report done")

        settings = MagicMock()
        settings.schedule_auto_approve = True
        settings.require_tool_approval = True
        settings.schedule_default_model = "gpt-4o-mini"
        settings.default_model = "gpt-4o-mini"
        settings.max_steps = 15
        settings.schedule_max_job_runtime = 600
        mock_settings.return_value = settings

        mock_loop = MagicMock()
        mock_loop.run_stream.side_effect = fake_stream
        mock_loop_cls.return_value = mock_loop
        mock_push.return_value = [PushResult("w1", "webhook", True, "sent")]

        job = ScheduledJob(
            id="job1",
            name="Daily",
            cron="0 9 * * *",
            prompt="Do report",
            push_channel_ids=["w1"],
        )
        result = run_scheduled_job(job)

        self.assertEqual(result.status, "success")
        self.assertIn("Report done", result.summary)
        mock_push.assert_called_once()

    @patch("agent.schedule.runner.is_job_running", return_value=True)
    @patch("agent.schedule.runner.append_run")
    def test_skips_when_running(self, mock_append, _mock_running):
        job = ScheduledJob(id="j", name="n", cron="0 9 * * *", prompt="x")
        result = run_scheduled_job(job)
        self.assertEqual(result.status, "skipped")
        mock_append.assert_called_once()


if __name__ == "__main__":
    unittest.main()
