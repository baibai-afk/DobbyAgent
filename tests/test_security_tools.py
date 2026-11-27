import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.interaction import apply_answer, apply_approval
from agent.memory import PendingInteraction, TaskMemory
from agent.sandbox import docker_executor
from agent.session_store import create_session, init_db, load_session, save_session
from agent.tools.edit import EditFileTool
from agent.tools.search import SearchFilesTool
from agent.approval import requires_approval
from agent.tools.shell import RunCommandTool, _validate_command


class WorkspaceTestCase(unittest.TestCase):
    def setUp(self):
        reset_settings()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name)
        self.patcher = patch("agent.tools.file.get_settings")
        self.mock_settings = self.patcher.start()
        self.addCleanup(self.patcher.stop)
        settings = MagicMock()
        settings.resolve_workspace.return_value = self.workspace.resolve()
        self.mock_settings.return_value = settings


class TestSearchFiles(WorkspaceTestCase):
    def test_glob_and_content_match(self):
        (self.workspace / "a.py").write_text("hello world\nfoo bar\n", encoding="utf-8")
        (self.workspace / "b.txt").write_text("nothing here\n", encoding="utf-8")

        tool = SearchFilesTool()
        glob_result = tool.run(pattern="*.py")
        self.assertTrue(glob_result.success)
        self.assertIn("a.py", glob_result.output)

        query_result = tool.run(pattern="*.py", query="hello")
        self.assertTrue(query_result.success)
        self.assertIn("a.py", query_result.output)
        self.assertIn("L1:", query_result.output)


class TestEditFile(WorkspaceTestCase):
    def test_replace_success(self):
        target = self.workspace / "sample.txt"
        target.write_text("alpha beta alpha\n", encoding="utf-8")
        tool = EditFileTool()

        result = tool.run(path="sample.txt", old_string="beta", new_string="gamma")
        self.assertTrue(result.success)
        self.assertEqual(target.read_text(encoding="utf-8"), "alpha gamma alpha\n")

    def test_replace_not_found(self):
        target = self.workspace / "sample.txt"
        target.write_text("hello\n", encoding="utf-8")
        tool = EditFileTool()

        result = tool.run(path="sample.txt", old_string="missing", new_string="x")
        self.assertFalse(result.success)
        self.assertIn("not found", result.output.lower())


class TestCommandWhitelist(unittest.TestCase):
    def setUp(self):
        reset_settings()

    @patch("agent.tools.shell.get_settings")
    def test_allows_non_whitelisted_after_validation(self, mock_settings):
        settings = MagicMock()
        settings.get_command_whitelist.return_value = ["echo", "git"]
        mock_settings.return_value = settings

        result = _validate_command("curl http://evil.com")
        self.assertIsNone(result)

    @patch("agent.config.get_settings")
    def test_non_whitelisted_requires_approval_even_when_disabled(self, mock_settings):
        settings = MagicMock()
        settings.get_command_whitelist.return_value = ["echo"]
        mock_settings.return_value = settings

        self.assertTrue(
            requires_approval(
                "run_command",
                require_approval=False,
                arguments={"command": "curl http://example.com"},
            )
        )
        self.assertFalse(
            requires_approval(
                "run_command",
                require_approval=False,
                arguments={"command": "echo hi"},
            )
        )
        self.assertFalse(
            requires_approval(
                "run_command",
                require_approval=True,
                arguments={"command": "echo hi"},
            )
        )
        self.assertFalse(
            requires_approval(
                "run_command",
                require_approval=True,
                arguments={"command": 'cmd /c "echo hi"'},
            )
        )
        settings.get_command_whitelist.return_value = ["echo", "dir"]
        self.assertTrue(
            requires_approval(
                "run_command",
                require_approval=True,
                arguments={"command": "echo hi && curl http://example.com"},
            )
        )
        settings.get_command_whitelist.return_value = ["echo"]
        self.assertTrue(
            requires_approval(
                "run_command",
                require_approval=True,
                arguments={"command": "echo hi && curl http://example.com"},
            )
        )

    @patch("agent.config.get_settings")
    def test_whitelisted_windows_command_patterns(self, mock_settings):
        settings = MagicMock()
        settings.get_command_whitelist.return_value = [
            "python",
            "npm",
            "echo",
            "dir",
            "pytest",
        ]
        mock_settings.return_value = settings

        cases = [
            "cd /d D:\\proj && npm test",
            'powershell -NoProfile -ExecutionPolicy Bypass -Command "dir"',
            r"C:\Python312\python.exe -m pytest -q",
            "pushd src && dir",
        ]
        for command in cases:
            with self.subTest(command=command):
                self.assertFalse(
                    requires_approval(
                        "run_command",
                        require_approval=True,
                        arguments={"command": command},
                    )
                )

    @patch("agent.config.get_settings")
    def test_command_risk_warning_for_non_whitelist(self, mock_settings):
        from agent.approval import command_risk_warning

        settings = MagicMock()
        settings.get_command_whitelist.return_value = ["echo"]
        mock_settings.return_value = settings

        warning = command_risk_warning("curl http://example.com")
        self.assertIsNotNone(warning)
        assert warning is not None
        self.assertIn("WARNING", warning)
        self.assertIn("curl", warning)

    @patch("agent.tools.shell.get_settings")
    def test_blocks_dangerous_rm(self, mock_settings):
        settings = MagicMock()
        settings.get_command_whitelist.return_value = ["rm"]
        mock_settings.return_value = settings

        result = _validate_command("rm -rf /")
        self.assertIsNotNone(result)
        assert result is not None
        self.assertIn("blocked", result.output.lower())

    @patch("agent.tools.shell.get_settings")
    def test_git_push_passes_validation(self, mock_settings):
        settings = MagicMock()
        settings.get_command_whitelist.return_value = ["git"]
        mock_settings.return_value = settings

        result = _validate_command("git push origin main")
        self.assertIsNone(result)

    @patch("agent.config.get_settings")
    def test_git_push_requires_approval(self, mock_settings):
        settings = MagicMock()
        settings.get_command_whitelist.return_value = ["git"]
        mock_settings.return_value = settings

        self.assertTrue(
            requires_approval(
                "run_command",
                require_approval=False,
                arguments={"command": "git push origin main"},
            )
        )

    @patch("agent.tools.shell.get_settings")
    def test_git_status_allowed(self, mock_settings):
        settings = MagicMock()
        settings.get_command_whitelist.return_value = ["git"]
        mock_settings.return_value = settings

        result = _validate_command("git status")
        self.assertIsNone(result)

    @patch("agent.config.get_settings")
    def test_file_edits_auto_allowed_when_approval_on(self, mock_settings):
        settings = MagicMock()
        settings.session_trust_approvals = True
        settings.approval_auto_allow_file_edits = True
        settings.http_require_approval = False
        mock_settings.return_value = settings

        self.assertFalse(
            requires_approval("write_file", require_approval=True, arguments={"path": "a.txt"})
        )
        self.assertFalse(
            requires_approval("edit_file", require_approval=True, arguments={"path": "a.txt"})
        )
        self.assertTrue(requires_approval("run_python", require_approval=True))

    @patch("agent.config.get_settings")
    def test_run_python_whitelist_auto_approves(self, mock_settings):
        settings = MagicMock()
        settings.get_command_whitelist.return_value = ["python"]
        mock_settings.return_value = settings

        self.assertFalse(
            requires_approval(
                "run_python",
                require_approval=True,
                arguments={"code": "print(1 + 1)"},
            )
        )
        self.assertFalse(
            requires_approval(
                "run_python",
                require_approval=True,
                arguments={"path": "scripts/check.py"},
            )
        )
        settings.get_command_whitelist.return_value = ["echo"]
        self.assertTrue(
            requires_approval(
                "run_python",
                require_approval=True,
                arguments={"code": "print(1 + 1)"},
            )
        )

    @patch("agent.config.get_settings")
    def test_session_trust_skips_repeat_approval(self, mock_settings):
        settings = MagicMock()
        settings.session_trust_approvals = True
        settings.approval_auto_allow_file_edits = True
        settings.http_require_approval = False
        settings.get_command_whitelist.return_value = ["echo", "git"]
        mock_settings.return_value = settings

        trusted = {"run_python"}
        self.assertFalse(
            requires_approval(
                "run_python",
                require_approval=True,
                trusted_tools=trusted,
            )
        )

    @patch("agent.config.get_settings")
    def test_trusted_run_command_still_blocks_non_whitelist(self, mock_settings):
        settings = MagicMock()
        settings.session_trust_approvals = True
        settings.approval_auto_allow_file_edits = True
        settings.http_require_approval = False
        settings.get_command_whitelist.return_value = ["echo"]
        mock_settings.return_value = settings

        trusted = {"run_command"}
        self.assertTrue(
            requires_approval(
                "run_command",
                require_approval=True,
                arguments={"command": "curl http://example.com"},
                trusted_tools=trusted,
            )
        )
        self.assertFalse(
            requires_approval(
                "run_command",
                require_approval=True,
                arguments={"command": "echo hi"},
                trusted_tools=trusted,
            )
        )

    @patch("agent.config.get_settings")
    def test_trusted_run_command_all_skips_non_whitelist(self, mock_settings):
        settings = MagicMock()
        settings.session_trust_approvals = True
        settings.approval_auto_allow_file_edits = True
        settings.http_require_approval = False
        settings.get_command_whitelist.return_value = ["echo"]
        mock_settings.return_value = settings

        trusted = {"run_command"}
        self.assertFalse(
            requires_approval(
                "run_command",
                require_approval=True,
                arguments={"command": "curl http://example.com"},
                trusted_tools=trusted,
                trust_non_whitelist_commands=True,
            )
        )

    @patch("agent.config.get_settings")
    def test_apply_approval_trust_all_commands(self, mock_settings):
        settings = MagicMock()
        settings.session_trust_approvals = True
        settings.audit_enabled = False
        mock_settings.return_value = settings

        memory = TaskMemory()
        memory.pending = PendingInteraction(
            kind="approval",
            tool_call={"id": "1", "name": "run_command", "arguments": {"command": "curl x"}},
            step=1,
        )
        apply_approval(memory, True, trust_session=True, trust_all_commands=True)
        self.assertTrue(memory.trust_non_whitelist_commands)

    def test_apply_approval_trust_all_without_trust_session(self) -> None:
        memory = TaskMemory()
        memory.pending = PendingInteraction(
            kind="approval",
            tool_call={"id": "1", "name": "run_command", "arguments": {"command": "curl x"}},
            step=1,
        )
        apply_approval(memory, True, trust_all_commands=True)
        self.assertTrue(memory.trust_non_whitelist_commands)

    @patch("agent.config.get_settings")
    def test_trust_all_skips_every_tool(self, mock_settings):
        settings = MagicMock()
        settings.session_trust_approvals = True
        settings.approval_auto_allow_file_edits = False
        settings.http_require_approval = True
        settings.get_command_whitelist.return_value = ["echo"]
        mock_settings.return_value = settings

        kwargs = dict(require_approval=True, trust_non_whitelist_commands=True)
        self.assertFalse(requires_approval("run_command", arguments={"command": "curl x"}, **kwargs))
        self.assertFalse(requires_approval("run_python", arguments={"code": "import os"}, **kwargs))
        self.assertFalse(requires_approval("write_file", arguments={"path": "a.txt"}, **kwargs))
        self.assertFalse(requires_approval("browser_click", arguments={}, **kwargs))
        self.assertFalse(requires_approval("mcp_test_tool", arguments={}, **kwargs))


class TestApprovalFlow(unittest.TestCase):
    def test_apply_approval_sets_flag(self):
        memory = TaskMemory()
        memory.pending = PendingInteraction(
            kind="approval",
            tool_call={"id": "1", "name": "write_file", "arguments": {"path": "a.txt"}},
            step=1,
        )
        apply_approval(memory, True)
        self.assertTrue(memory.pending.approved)

    @patch("agent.config.get_settings")
    def test_apply_approval_trusts_tool_for_session(self, mock_settings):
        settings = MagicMock()
        settings.session_trust_approvals = True
        mock_settings.return_value = settings

        memory = TaskMemory()
        memory.pending = PendingInteraction(
            kind="approval",
            tool_call={"id": "1", "name": "run_command", "arguments": {"command": "echo hi"}},
            step=1,
        )
        apply_approval(memory, True, trust_session=True)
        self.assertTrue(memory.pending.approved)
        self.assertIn("run_command", memory.trusted_tools)

    def test_apply_answer_sets_text(self):
        memory = TaskMemory()
        memory.pending = PendingInteraction(
            kind="ask_user",
            tool_call={"id": "2", "name": "ask_user", "arguments": {"question": "Q?"}},
            step=2,
        )
        apply_answer(memory, "yes")
        self.assertEqual(memory.pending.answer, "yes")


class TestPendingPersistence(unittest.TestCase):
    def setUp(self):
        reset_settings()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name)
        patcher = patch("agent.session_store.get_settings")
        self.mock_settings = patcher.start()
        self.addCleanup(patcher.stop)
        settings = MagicMock()
        settings.resolve_workspace.return_value = self.workspace
        self.mock_settings.return_value = settings
        init_db()

    def test_pending_roundtrip(self):
        session_id = create_session("pending-test")
        memory = TaskMemory(session_id=session_id, title="pending-test")
        memory.pending = PendingInteraction(
            kind="approval",
            tool_call={"id": "x", "name": "edit_file", "arguments": {}},
            step=3,
            approved=None,
        )
        memory.resume_step = 3
        save_session(memory)

        loaded = load_session(session_id)
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertIsNotNone(loaded.pending)
        assert loaded.pending is not None
        self.assertEqual(loaded.pending.kind, "approval")
        self.assertEqual(loaded.pending.step, 3)
        self.assertEqual(loaded.resume_step, 3)


class TestDockerExecutor(unittest.TestCase):
    def setUp(self):
        reset_settings()
        docker_executor.reset_docker_cache()

    @patch("agent.sandbox.docker_executor.subprocess.run")
    def test_is_docker_available_true(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0)
        self.assertTrue(docker_executor.is_docker_available())

    @patch("agent.sandbox.docker_executor.subprocess.run")
    def test_is_docker_available_false(self, mock_run):
        mock_run.return_value = MagicMock(returncode=1)
        docker_executor.reset_docker_cache()
        self.assertFalse(docker_executor.is_docker_available())

    @patch("agent.sandbox.docker_executor.is_docker_available", return_value=True)
    @patch("agent.sandbox.docker_executor.subprocess.run")
    @patch("agent.sandbox.docker_executor.get_settings")
    def test_run_in_container_uses_network_none(
        self, mock_settings, mock_run, _mock_docker
    ):
        settings = MagicMock()
        settings.docker_enabled = True
        settings.resolve_workspace.return_value = Path("d:/AGENT")
        settings.docker_network = "none"
        settings.docker_image = "python:3.12-slim"
        settings.shell_timeout = 30
        mock_settings.return_value = settings
        mock_run.return_value = MagicMock(returncode=0, stdout="ok", stderr="")

        result = docker_executor.run_in_container("echo hi")
        self.assertTrue(result.success)
        cmd = mock_run.call_args[0][0]
        self.assertIn("--network", cmd)
        self.assertIn("none", cmd)
        self.assertIn("[sandbox] docker", result.output)


if __name__ == "__main__":
    unittest.main()
