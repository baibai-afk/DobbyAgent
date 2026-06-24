import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from agent.config import reset_settings
from agent.dashboard.api import create_app
from agent.memory import AgentEvent
from agent.trace.store import finalize_run, start_run_trace, write_run_event


class TestDashboardSse(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_stream_requires_api_key(self) -> None:
        with patch("agent.dashboard.api.get_settings") as mock_settings:
            mock_settings.return_value.dashboard_api_key = "secret"
            mock_settings.return_value.dashboard_sse_enabled = True
            mock_settings.return_value.dashboard_sse_poll_ms = 50
            client = TestClient(create_app())
            response = client.get("/api/runs/abc/stream")
            self.assertEqual(response.status_code, 401)

    def test_stream_emits_trace_event(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.trace.store.get_settings") as trace_settings:
                trace_settings.return_value.resolve_workspace.return_value = workspace
                run_id = start_run_trace(session_id="s1", goal="g", model="m")
                write_run_event(run_id, AgentEvent(type="thought", content="hi", metadata={}))
                finalize_run(run_id, __import__("agent.memory", fromlist=["TaskMemory"]).TaskMemory(), status="completed")

                with patch("agent.dashboard.api.get_settings") as mock_settings:
                    mock_settings.return_value.dashboard_api_key = "secret"
                    mock_settings.return_value.dashboard_sse_enabled = True
                    mock_settings.return_value.dashboard_sse_poll_ms = 10
                    mock_settings.return_value.audit_enabled = False
                    client = TestClient(create_app())
                    with client.stream(
                        "GET",
                        f"/api/runs/{run_id}/stream?after=0",
                        headers={"Authorization": "Bearer secret"},
                    ) as response:
                        self.assertEqual(response.status_code, 200)
                        chunks = []
                        for chunk in response.iter_text():
                            chunks.append(chunk)
                            if "event: done" in chunk or "event: trace" in chunk:
                                break
                        body = "".join(chunks)
                        self.assertIn("event: trace", body)
                        self.assertIn("thought", body)

    def test_children_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.trace.store.get_settings") as trace_settings:
                trace_settings.return_value.resolve_workspace.return_value = workspace
                parent_id = start_run_trace(session_id="s1", goal="parent", model="m", kind="main")
                child_id = start_run_trace(
                    session_id="s1",
                    goal="child",
                    model="m",
                    parent_run_id=parent_id,
                    role="researcher",
                    depth=1,
                    kind="subagent",
                )

                with patch("agent.dashboard.api.get_settings") as mock_settings:
                    mock_settings.return_value.dashboard_api_key = "secret"
                    mock_settings.return_value.audit_enabled = False
                    client = TestClient(create_app())
                    response = client.get(
                        f"/api/runs/{parent_id}/children",
                        headers={"Authorization": "Bearer secret"},
                    )
                    self.assertEqual(response.status_code, 200)
                    data = response.json()
                    self.assertEqual(len(data), 1)
                    self.assertEqual(data[0]["run_id"], child_id)


if __name__ == "__main__":
    unittest.main()
