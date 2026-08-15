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

    def test_health_head(self) -> None:
        res = self.client.head("/api/health")
        self.assertEqual(res.status_code, 200)

    def test_list_skills(self) -> None:
        with patch("agent.desktop.routes_skills.load_skill_rows", return_value=[]):
            res = self.client.get("/api/skills")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), [])

    def test_init_skill(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.skills.init.get_settings") as mock_settings:
                from agent.config import Settings

                mock_settings.return_value = Settings(workspace_root=workspace)
                res = self.client.post(
                    "/api/skills/init",
                    json={"name": "code-review", "description": "Review code"},
                )
                self.assertEqual(res.status_code, 200)
                data = res.json()
                self.assertEqual(data["name"], "code-review")
                self.assertTrue(Path(data["path"]).is_file())

    def test_init_skill_invalid_name(self) -> None:
        res = self.client.post(
            "/api/skills/init",
            json={"name": "Bad Name", "description": "x"},
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("detail", res.json())

    def test_skill_get_update_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            from agent.config import Settings

            settings = Settings(workspace_root=workspace)
            skill_name = "crud-test-skill"
            with patch("agent.config.get_settings", return_value=settings):
                init_res = self.client.post(
                    "/api/skills/init",
                    json={"name": skill_name, "description": "Do things"},
                )
                self.assertEqual(init_res.status_code, 200)

                get_res = self.client.get(f"/api/skills/{skill_name}")
                self.assertEqual(get_res.status_code, 200)
                data = get_res.json()
                self.assertEqual(data["name"], skill_name)
                self.assertIn("body", data)

                put_res = self.client.put(
                    f"/api/skills/{skill_name}",
                    json={
                        "description": "Updated desc",
                        "body": "# Updated\n\n1. step",
                        "keywords": "test",
                    },
                )
                self.assertEqual(put_res.status_code, 200)

                del_res = self.client.delete(f"/api/skills/{skill_name}")
                self.assertEqual(del_res.status_code, 200)
                self.assertEqual(del_res.json()["status"], "deleted")

                missing = self.client.get(f"/api/skills/{skill_name}")
                self.assertEqual(missing.status_code, 404)

    def test_list_sessions(self) -> None:
        with patch("agent.desktop.routes_sessions.list_sessions", return_value=[]):
            res = self.client.get("/api/sessions")
        self.assertEqual(res.status_code, 200)

    def test_chat_stream_requires_message(self) -> None:
        res = self.client.post("/api/chat/stream", json={"message": "  "})
        self.assertEqual(res.status_code, 400)

    def test_chat_stream_plan_mode_flag(self) -> None:
        captured: dict[str, bool] = {}

        def fake_stream(goal, memory=None, *, resume=False, plan_mode=False):
            captured["plan_mode"] = plan_mode
            if memory is not None:
                memory.messages.append({"role": "user", "content": goal})
            yield AgentEvent(type="final", content="done", metadata={})

        with patch("agent.desktop.chat.AgentLoop") as mock_loop_cls:
            instance = mock_loop_cls.return_value
            instance.run_stream.side_effect = fake_stream
            with patch("agent.desktop.chat.build_agent_registry"):
                with patch("agent.desktop.chat.new_session_id", return_value="sess-plan"):
                    res = self.client.post(
                        "/api/chat/stream",
                        json={"message": "hello", "plan_mode": True},
                    )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(captured.get("plan_mode"))

    def test_chat_stream_mock(self) -> None:
        from agent.memory import AgentEvent

        def fake_stream(goal, memory=None, *, resume=False, plan_mode=False):
            if memory is not None:
                memory.messages.append({"role": "user", "content": goal})
                memory.events.append(AgentEvent(type="final", content="done", metadata={}))
            yield AgentEvent(type="final", content="done", metadata={})

        with patch("agent.desktop.chat.AgentLoop") as mock_loop_cls:
            instance = mock_loop_cls.return_value
            instance.run_stream.side_effect = fake_stream
            with patch("agent.desktop.chat.build_agent_registry"):
                with patch("agent.desktop.chat.new_session_id", return_value="sess1"):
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

        def fake_stream(goal, memory=None, *, resume=False, plan_mode=False):
            if not resume:
                assert memory is not None
                memory.messages.append({"role": "user", "content": goal})
                memory.pending = pending
                yield AgentEvent(type="tool_call", content="bash", metadata={})
            else:
                memory.events.append(AgentEvent(type="final", content="approved", metadata={}))
                yield AgentEvent(type="final", content="approved", metadata={})

        with patch("agent.desktop.chat.AgentLoop") as mock_loop_cls:
            instance = mock_loop_cls.return_value
            instance.run_stream.side_effect = fake_stream
            with patch("agent.desktop.chat.build_agent_registry"):
                with patch("agent.desktop.chat.new_session_id", return_value="sess-approve"):
                    with self.client.stream(
                        "POST",
                        "/api/chat/stream",
                        json={"message": "run bash"},
                    ) as stream_res:
                        body = stream_res.read().decode("utf-8")
                    resume_res = self.client.post(
                        "/api/chat/resume",
                        json={"session_id": "sess-approve", "approved": True},
                    )
        self.assertIn("paused", body)
        self.assertEqual(resume_res.status_code, 200)
        self.assertIn("final", resume_res.text)

    def test_session_attach_and_detach(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            file_path = Path(tmp) / "note.txt"
            file_path.write_text("hello attach", encoding="utf-8")
            from agent.config import Settings

            settings = Settings(workspace_root=Path(tmp))
            with patch("agent.config.get_settings", return_value=settings):
                with patch("agent.desktop.routes_sessions.load_session") as mock_load:
                    memory = TaskMemory(session_id="sess-attach2")
                    mock_load.return_value = memory
                    with patch("agent.desktop.routes_sessions.save_session"):
                        attach_res = self.client.post(
                            "/api/sessions/sess-attach2/attach",
                            json={"paths": [str(file_path)]},
                        )
                        path = attach_res.json()["attachments"][0]["path"]
                        detach_res = self.client.request(
                            "DELETE",
                            "/api/sessions/sess-attach2/attachments",
                            json={"path": path},
                        )
            self.assertEqual(attach_res.status_code, 200)
            self.assertEqual(attach_res.json()["count"], 1)
            self.assertEqual(len(attach_res.json()["attachments"]), 1)
            self.assertEqual(detach_res.status_code, 200)
            self.assertEqual(detach_res.json()["attachments"], [])

    def test_patch_agent_behavior_settings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            resolved = str(workspace.resolve())
            self.client.patch("/api/settings", json={"workspace_root": resolved})
            res = self.client.patch(
                "/api/settings",
                json={
                    "skills_auto_create_confirm": False,
                    "skills_auto_create": True,
                    "subagent_max_parallel": 5,
                },
            )
            self.assertEqual(res.status_code, 200)
            self.assertFalse(res.json()["skills_auto_create_confirm"])
            self.assertEqual(res.json()["subagent_max_parallel"], 5)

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

    def test_patch_shell_timeout(self) -> None:
        res = self.client.patch("/api/settings", json={"shell_timeout": 120})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["shell_timeout"], 120)

    def test_patch_shell_timeout_rejects_invalid(self) -> None:
        res = self.client.patch("/api/settings", json={"shell_timeout": 0})
        self.assertEqual(res.status_code, 400)

    def test_patch_shell_timeout_persists_after_reload(self) -> None:
        res = self.client.patch("/api/settings", json={"shell_timeout": 180})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["shell_timeout"], 180)
        from agent.config import get_settings, reset_settings

        reset_settings()
        self.assertEqual(get_settings().shell_timeout, 180)

    def test_session_attach(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            file_path = Path(tmp) / "note.txt"
            file_path.write_text("hello attach", encoding="utf-8")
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
        from agent.memory import AgentEvent

        with patch("agent.desktop.chat.AgentLoop") as mock_loop_cls:
            instance = mock_loop_cls.return_value

            def fake_stream(goal, memory=None, *, resume=False, plan_mode=False):
                if memory is not None:
                    memory.messages.append({"role": "user", "content": goal})
                    memory.events.append(AgentEvent(type="final", content="done", metadata={}))
                yield AgentEvent(type="final", content="done", metadata={})

            instance.run_stream.side_effect = fake_stream
            with patch("agent.desktop.chat.build_agent_registry"):
                with patch("agent.desktop.chat.new_session_id", return_value="sess-goal"):
                    with patch("agent.desktop.api.prepare_turn_goal") as mock_prepare:
                        res = self.client.post(
                            "/api/chat/stream",
                            json={"message": "fix CI pipeline", "goal_mode": True},
                        )
        self.assertEqual(res.status_code, 200)
        mock_prepare.assert_called_once()
        self.assertIn("final", res.text)

    def test_chat_stream_goal_mode_keeps_goal_after_stream(self) -> None:
        from agent.goal.models import GoalState, SessionGoal
        from agent.memory import AgentEvent

        goal = SessionGoal(
            session_id="sess-goal-keep",
            description="fix CI pipeline",
            state=GoalState.Active,
        )

        def fake_stream(goal_text, memory=None, *, resume=False, plan_mode=False):
            assert memory is not None
            memory.messages.append({"role": "user", "content": goal_text})
            memory.events.append(AgentEvent(type="final", content="done", metadata={}))
            yield AgentEvent(type="final", content="done", metadata={})

        with patch("agent.desktop.chat.AgentLoop") as mock_loop_cls:
            mock_loop_cls.return_value.run_stream.side_effect = fake_stream
            with patch("agent.desktop.chat.build_agent_registry"):
                with patch("agent.desktop.chat.new_session_id", return_value="sess-goal-keep"):
                    with patch("agent.desktop.api.prepare_turn_goal") as mock_prepare:
                        def start_goal(memory, message):
                            memory.session_goal = goal
                            return "Goal started"

                        mock_prepare.side_effect = start_goal
                        res = self.client.post(
                            "/api/chat/stream",
                            json={"message": "fix CI pipeline", "goal_mode": True},
                        )
                        runtime = __import__(
                            "agent.desktop.chat", fromlist=["get_runtime"]
                        ).get_runtime("sess-goal-keep")
        self.assertEqual(res.status_code, 200)
        self.assertIsNotNone(runtime)
        assert runtime is not None
        self.assertIsNotNone(runtime.memory.session_goal)
        self.assertEqual(runtime.memory.session_goal.description, "fix CI pipeline")

    def test_chat_stream_goal_mode_not_finalized_on_pause(self) -> None:
        from agent.memory import AgentEvent, PendingInteraction

        pending = PendingInteraction(
            kind="approval",
            tool_call={"name": "bash", "arguments": {"command": "echo hi"}},
            step=1,
        )

        def fake_stream(goal, memory=None, *, resume=False, plan_mode=False):
            assert memory is not None
            memory.messages.append({"role": "user", "content": goal})
            memory.pending = pending
            yield AgentEvent(type="tool_call", content="bash", metadata={})

        with patch("agent.desktop.chat.AgentLoop") as mock_loop_cls:
            instance = mock_loop_cls.return_value
            instance.run_stream.side_effect = fake_stream
            with patch("agent.desktop.chat.build_agent_registry"):
                with patch("agent.desktop.chat.new_session_id", return_value="sess-goal-pause"):
                    with patch("agent.desktop.api.prepare_turn_goal"):
                        res = self.client.post(
                            "/api/chat/stream",
                            json={"message": "run bash", "goal_mode": True},
                        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("paused", res.text)

    def test_prepare_turn_goal_cancels_existing(self) -> None:
        from agent.desktop.routes_goal import prepare_turn_goal
        from agent.goal.models import GoalState, SessionGoal
        from agent.memory import TaskMemory

        memory = TaskMemory(session_id="s1")
        memory.session_goal = SessionGoal(
            session_id="s1",
            description="old goal",
            state=GoalState.Active,
        )
        with patch("agent.desktop.routes_goal.execute_goal_command") as mock_exec:
            mock_exec.return_value = "Goal started"
            prepare_turn_goal(memory, "new goal")
        self.assertEqual(mock_exec.call_count, 2)
        actions = [call.args[1].action for call in mock_exec.call_args_list]
        self.assertEqual(actions, ["cancel", "start"])

    def test_finalize_turn_goal_clears_active_goal(self) -> None:
        from agent.desktop.routes_goal import finalize_turn_goal
        from agent.goal.models import GoalState, SessionGoal
        from agent.memory import TaskMemory

        memory = TaskMemory(session_id="s1")
        memory.session_goal = SessionGoal(
            session_id="s1",
            description="task",
            state=GoalState.Active,
        )
        with patch("agent.desktop.routes_goal.execute_goal_command") as mock_exec:
            finalize_turn_goal(memory)
        mock_exec.assert_called_once()
        self.assertEqual(mock_exec.call_args.args[1].action, "cancel")

    def test_workspace_list_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / "readme.md").write_text("hello", encoding="utf-8")
            (workspace / "src").mkdir()
            (workspace / "src" / "main.py").write_text("print(1)", encoding="utf-8")
            with patch("agent.desktop.routes_workspace.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace.resolve()
                res = self.client.get("/api/workspace/list")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["path"], "")
        names = {e["name"] for e in data["entries"]}
        self.assertIn("readme.md", names)
        self.assertIn("src", names)

    def test_workspace_list_subdir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / "src").mkdir()
            (workspace / "src" / "main.py").write_text("print(1)", encoding="utf-8")
            with patch("agent.desktop.routes_workspace.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace.resolve()
                with patch("agent.tools.file.get_settings", mock_settings):
                    res = self.client.get("/api/workspace/list", params={"path": "src"})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["path"], "src")
        self.assertEqual([e["name"] for e in data["entries"]], ["main.py"])

    def test_workspace_list_show_hidden(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            (workspace / ".agent").mkdir()
            (workspace / ".agent" / "MEMORY.md").write_text("mem", encoding="utf-8")
            with patch("agent.desktop.routes_workspace.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace.resolve()
                hidden = self.client.get("/api/workspace/list")
                shown = self.client.get("/api/workspace/list", params={"show_hidden": "true"})
        self.assertEqual(hidden.status_code, 200)
        self.assertEqual(shown.status_code, 200)
        self.assertNotIn(".agent", {e["name"] for e in hidden.json()["entries"]})
        self.assertIn(".agent", {e["name"] for e in shown.json()["entries"]})

    def test_workspace_resolve(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            sample = workspace / "a.txt"
            sample.write_text("x", encoding="utf-8")
            with patch("agent.tools.file.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace.resolve()
                res = self.client.get("/api/workspace/resolve", params={"path": "a.txt"})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["is_file"])
        self.assertIn("a.txt", data["absolute_path"])

    def test_workspace_preview_binary_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            sample = workspace / "archive.zip"
            sample.write_bytes(b"PK\x03\x04")
            with patch("agent.tools.file.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace.resolve()
                res = self.client.get("/api/workspace/preview", params={"path": "archive.zip"})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["kind"], "binary")
        self.assertFalse(data["previewable"])

    def test_patch_session_title(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.session_store.get_settings") as mock_settings:
                from agent.config import Settings

                mock_settings.return_value = Settings(workspace_root=workspace)
                from agent.session_store import create_session

                sid = create_session("新建任务")
                res = self.client.patch(f"/api/sessions/{sid}", json={"title": "我的任务"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["title"], "我的任务")

    def test_memory_proposal_apply_dismiss(self) -> None:
        with patch("agent.memory_system.proposals.get_proposal") as mock_get:
            with patch("agent.memory_system.proposals.update_proposal_status") as mock_update:
                mock_get.return_value = {
                    "id": "p1",
                    "title": "T",
                    "rationale": "R",
                    "steps": ["s1"],
                    "status": "draft",
                }
                mock_update.return_value = True
                apply_res = self.client.post("/api/memory/proposals/p1/apply")
                dismiss_res = self.client.post("/api/memory/proposals/p1/dismiss")
        self.assertEqual(apply_res.status_code, 200)
        self.assertEqual(apply_res.json()["status"], "accepted")
        self.assertEqual(dismiss_res.status_code, 200)
        self.assertEqual(dismiss_res.json()["status"], "dismissed")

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

    def test_chat_cancel_sets_cancel_event(self) -> None:
        from agent.desktop import chat as chat_mod

        runtime = chat_mod.create_draft_runtime()
        sid = runtime.memory.session_id
        chat_mod._runtimes[sid] = runtime
        self.assertIsNone(runtime.memory.cancel_event)

        res = self.client.post("/api/chat/cancel", json={"session_id": sid})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "cancelled")
        self.assertIsNotNone(runtime.memory.cancel_event)
        self.assertTrue(runtime.memory.cancel_event.is_set())

    def test_chat_cancel_unknown_session(self) -> None:
        res = self.client.post("/api/chat/cancel", json={"session_id": "missing-session"})
        self.assertEqual(res.status_code, 404)


if __name__ == "__main__":
    unittest.main()
