import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from agent.config import reset_settings
from agent.dashboard.api import create_app
from agent.trace.store import start_run_trace, write_run_event
from agent.memory import AgentEvent


class TestDashboardApi(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_runs_requires_api_key(self) -> None:
        with patch("agent.dashboard.api.get_settings") as mock_settings:
            mock_settings.return_value.dashboard_api_key = "secret"
            client = TestClient(create_app())
            response = client.get("/api/runs")
            self.assertEqual(response.status_code, 401)

    def test_runs_with_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.trace.store.get_settings") as trace_settings:
                trace_settings.return_value.resolve_workspace.return_value = workspace
                run_id = start_run_trace(session_id="s1", goal="g", model="m")
                write_run_event(run_id, AgentEvent(type="thought", content="hi", metadata={}))

                with patch("agent.dashboard.api.get_settings") as mock_settings:
                    mock_settings.return_value.dashboard_api_key = "secret"
                    mock_settings.return_value.audit_enabled = False
                    client = TestClient(create_app())
                    response = client.get("/api/runs", headers={"Authorization": "Bearer secret"})
                    self.assertEqual(response.status_code, 200)
                    data = response.json()
                    self.assertEqual(len(data), 1)

    def test_session_detail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.session_store.get_settings") as store_settings:
                store_settings.return_value.resolve_workspace.return_value = workspace
                from agent.memory import TaskMemory
                from agent.session_store import create_session, save_session

                mem = TaskMemory(session_id=create_session("Test chat"))
                mem.add_user_message("hello")
                mem.record_event(AgentEvent(type="final", content="hi there", metadata={}))
                save_session(mem)
                session_id = mem.session_id

                with patch("agent.dashboard.api.get_settings") as mock_settings:
                    mock_settings.return_value.dashboard_api_key = "secret"
                    mock_settings.return_value.audit_enabled = False
                    client = TestClient(create_app())
                    response = client.get(
                        f"/api/sessions/{session_id}",
                        headers={"Authorization": "Bearer secret"},
                    )
                    self.assertEqual(response.status_code, 200)
                    detail = response.json()
                    self.assertEqual(detail["session_id"], session_id)
                    self.assertTrue(detail["turns"])

    def test_schedule_runs_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.schedule.store.get_settings") as sched_settings:
                sched_settings.return_value.resolve_workspace.return_value = workspace
                from agent.schedule.models import JobRunResult
                from agent.schedule.store import append_run

                append_run(JobRunResult(job_id="job1", status="ok", summary="s", finished_at=1.0))
                with patch("agent.dashboard.api.get_settings") as mock_settings:
                    mock_settings.return_value.dashboard_api_key = "secret"
                    mock_settings.return_value.audit_enabled = False
                    client = TestClient(create_app())
                    response = client.get(
                        "/api/schedules/runs",
                        headers={"Authorization": "Bearer secret"},
                    )
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(len(response.json()), 1)

    def test_audit_event_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            audit_file = workspace / ".agent" / "audit" / "events.jsonl"
            audit_file.parent.mkdir(parents=True)
            audit_file.write_text(
                json.dumps({"event": "guardrail_block", "ts": 1}) + "\n"
                + json.dumps({"event": "tool_approval", "ts": 2}) + "\n",
                encoding="utf-8",
            )
            with patch("agent.security.audit.get_settings") as audit_settings:
                audit_settings.return_value.resolve_workspace.return_value = workspace
                audit_settings.return_value.audit_enabled = True
                with patch("agent.dashboard.api.get_settings") as mock_settings:
                    mock_settings.return_value.dashboard_api_key = "secret"
                    mock_settings.return_value.audit_enabled = True
                    client = TestClient(create_app())
                    response = client.get(
                        "/api/audit?event=guardrail_block",
                        headers={"Authorization": "Bearer secret"},
                    )
                    self.assertEqual(response.status_code, 200)
                    data = response.json()
                    self.assertEqual(len(data), 1)
                    self.assertEqual(data[0]["event"], "guardrail_block")


if __name__ == "__main__":
    unittest.main()
