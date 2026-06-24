import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from agent.config import reset_settings
from agent.desktop.api import create_app
from agent.memory import AgentEvent, PendingInteraction, TaskMemory


class TestDesktopApi(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        from agent.desktop import chat as chat_mod

        chat_mod._runtimes.clear()
        self.client = TestClient(create_app())

    def test_health(self) -> None:
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "ok")

    def test_list_skills(self) -> None:
        with patch("agent.desktop.routes_skills.load_skill_rows", return_value=[]):
            res = self.client.get("/api/skills")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), [])

    def test_list_sessions(self) -> None:
        with patch("agent.desktop.routes_sessions.list_sessions", return_value=[]):
            res = self.client.get("/api/sessions")
        self.assertEqual(res.status_code, 200)

    def test_chat_stream_requires_message(self) -> None:
        res = self.client.post("/api/chat/stream", json={"message": "  "})
        self.assertEqual(res.status_code, 400)

    def test_chat_stream_mock(self) -> None:
        from agent.memory import AgentEvent

        def fake_stream(goal, memory=None, *, resume=False):
            yield AgentEvent(type="final", content="done", metadata={})

        with patch("agent.desktop.chat.AgentLoop") as mock_loop_cls:
            instance = mock_loop_cls.return_value
            instance.run_stream.side_effect = fake_stream
            with patch("agent.desktop.chat.build_agent_registry"):
                with patch("agent.desktop.chat.create_session", return_value="sess1"):
                    res = self.client.post(
                        "/api/chat/stream",
                        json={"message": "hello"},
                    )
        self.assertEqual(res.status_code, 200)
        self.assertIn("final", res.text)

    def test_chat_approval_pause_and_resume(self) -> None:
        pending = PendingInteraction(
            kind="approval",
            tool_call={"name": "bash", "arguments": {"command": "echo hi"}},
            step=1,
        )

        def fake_stream(goal, memory=None, *, resume=False):
            if not resume:
                assert memory is not None
                memory.pending = pending
                yield AgentEvent(type="tool_call", content="bash", metadata={})
            else:
                yield AgentEvent(type="final", content="approved", metadata={})

        with patch("agent.desktop.chat.AgentLoop") as mock_loop_cls:
            instance = mock_loop_cls.return_value
            instance.run_stream.side_effect = fake_stream
            with patch("agent.desktop.chat.build_agent_registry"):
                with patch("agent.desktop.chat.create_session", return_value="sess-approve"):
                    stream_res = self.client.post(
                        "/api/chat/stream",
                        json={"message": "run bash"},
                    )
                    resume_res = self.client.post(
                        "/api/chat/resume",
                        json={"session_id": "sess-approve", "approved": True},
                    )
        self.assertEqual(stream_res.status_code, 200)
        self.assertIn("paused", stream_res.text)
        self.assertEqual(resume_res.status_code, 200)
        self.assertIn("final", resume_res.text)

    def test_memory_show(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.desktop.routes_memory.get_settings") as mock_settings, patch(
                "agent.desktop.routes_memory.read_memory", return_value="mem"
            ), patch("agent.desktop.routes_memory.memory_path") as mock_path, patch(
                "agent.desktop.routes_memory.get_vector_store"
            ) as mock_store:
                mock_settings.return_value.memory_vector_backend = "sqlite"
                mock_settings.return_value.memory_tiered_recall_enabled = True
                mock_path.return_value = workspace / "MEMORY.md"
                mock_store.return_value.stats.return_value = {"chunks": 0, "documents": 0}
                res = self.client.get("/api/memory")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["content"], "mem")

    def test_kb_documents_scope_kb(self) -> None:
        all_docs = [
            {"path": "src/agent/main.py", "collection": "workspace", "indexed_at": 1, "stale": 0},
            {"path": ".agent/kb/default/readme.md", "collection": "default", "indexed_at": 2, "stale": 0},
        ]
        with patch("agent.desktop.routes_kb.list_documents", return_value=all_docs):
            res = self.client.get("/api/kb/documents?scope=kb")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["filename"], "readme.md")
        self.assertEqual(data[0]["collection"], "default")
        self.assertNotIn("src/", data[0]["path"])

    def test_kb_upload_files(self) -> None:
        with patch("agent.desktop.routes_kb.upload_to_collection", return_value=".agent/kb/default/test.txt"):
            res = self.client.post(
                "/api/kb/upload-files",
                data={"collection": "default"},
                files=[("files", ("test.txt", b"hello kb", "text/plain"))],
            )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["uploaded"], [".agent/kb/default/test.txt"])

    def test_patch_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            resolved = str(workspace.resolve())
            res = self.client.patch("/api/settings", json={"workspace_root": resolved})
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertEqual(data["workspace_root"], resolved)
            self.assertIn(resolved, data.get("recent_workspaces", []))

    def test_session_attach(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            file_path = Path(tmp) / "note.txt"
            file_path.write_text("hello attach", encoding="utf-8")
            with patch("agent.desktop.routes_sessions.create_session", return_value="sess-attach"):
                with patch("agent.desktop.routes_sessions.load_session") as mock_load:
                    from agent.memory import TaskMemory

                    memory = TaskMemory(session_id="sess-attach")
                    mock_load.return_value = memory
                    with patch("agent.desktop.routes_sessions.save_session"):
                        res = self.client.post(
                            "/api/sessions/sess-attach/attach",
                            json={"paths": [str(file_path)]},
                        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["count"], 1)

    def test_session_goal_status(self) -> None:
        from agent.goal.models import GoalState, SessionGoal
        from agent.memory import TaskMemory

        with patch("agent.desktop.routes_goal.load_session") as mock_load:
            memory = TaskMemory(session_id="g1")
            memory.session_goal = SessionGoal(
                session_id="g1",
                description="fix tests",
                state=GoalState.Active,
            )
            mock_load.return_value = memory
            res = self.client.get("/api/sessions/g1/goal")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["goal"]["description"], "fix tests")

    def test_chat_stream_goal_mode_starts_goal(self) -> None:
        from agent.memory import AgentEvent, TaskMemory

        captured: dict[str, object] = {}

        def fake_stream(goal, memory=None, *, resume=False):
            captured["goal"] = goal
            captured["session_goal"] = memory.session_goal if memory else None
            yield AgentEvent(type="final", content="done", metadata={})

        with patch("agent.desktop.chat.AgentLoop") as mock_loop_cls:
            instance = mock_loop_cls.return_value
            instance.run_stream.side_effect = fake_stream
            with patch("agent.desktop.chat.build_agent_registry"):
                with patch("agent.desktop.chat.create_session", return_value="sess-goal"):
                    with patch("agent.desktop.routes_goal.execute_goal_command") as mock_goal:
                        mock_goal.return_value = "Goal started"
                        res = self.client.post(
                            "/api/chat/stream",
                            json={"message": "fix CI pipeline", "goal_mode": True},
                        )
        self.assertEqual(res.status_code, 200)
        mock_goal.assert_called_once()
        self.assertIn("final", res.text)

    def test_workspace_preview_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            sample = workspace / "a.txt"
            sample.write_text("hello preview", encoding="utf-8")
            with patch("agent.tools.file.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace.resolve()
                res = self.client.get("/api/workspace/preview", params={"path": "a.txt"})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["kind"], "text")
        self.assertEqual(data["content"], "hello preview")
        self.assertEqual(data["filename"], "a.txt")
        self.assertFalse(data["truncated"])

    def test_workspace_preview_not_found(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.tools.file.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace.resolve()
                res = self.client.get("/api/workspace/preview", params={"path": "missing.txt"})
        self.assertEqual(res.status_code, 404)

    def test_workspace_preview_outside_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.tools.file.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace.resolve()
                res = self.client.get("/api/workspace/preview", params={"path": "../outside.txt"})
        self.assertEqual(res.status_code, 403)

    def test_workspace_preview_url(self) -> None:
        with patch("agent.desktop.routes_workspace.validate_http_url"):
            res = self.client.get(
                "/api/workspace/preview",
                params={"url": "https://example.com/page"},
            )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["kind"], "url")
        self.assertEqual(data["url"], "https://example.com/page")


if __name__ == "__main__":
    unittest.main()
