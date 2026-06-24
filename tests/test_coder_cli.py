import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from agent.coder_cli.auth_sync import sync_coder_cli_credentials
from agent.coder_cli.runner import (
    build_cli_argv,
    build_coder_prompt,
    is_coder_cli_available,
    parse_cli_output,
    run_coder_cli,
)
from agent.config import Settings, reset_settings
from agent.memory import TaskMemory
from agent.multi.runner import _execute_subagent


class TestCoderCliRunner(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_build_prompt_includes_handoff_schema(self) -> None:
        text = build_coder_prompt("Fix tests", "src/main.py")
        self.assertIn("Fix tests", text)
        self.assertIn("files_changed", text)

    def test_build_argv_run_subcommand(self) -> None:
        argv = build_cli_argv(
            binary="opencode",
            model="deepseek/deepseek-chat",
            prompt="hello",
            use_run_subcommand=True,
        )
        self.assertEqual(argv[0], "opencode")
        self.assertIn("run", argv)

    def test_parse_cli_output_json_handoff(self) -> None:
        payload = {
            "status": "done",
            "summary": "Patched main.py",
            "files_changed": ["main.py"],
            "commands_run": [],
            "artifacts": [],
            "blockers": [],
            "verify_suggestions": [],
        }
        handoff = parse_cli_output(json.dumps(payload))
        self.assertEqual(handoff["summary"], "Patched main.py")

    @patch("agent.coder_cli.runner.get_settings")
    def test_is_coder_cli_available_when_disabled(self, mock_settings) -> None:
        mock_settings.return_value.coder_cli_enabled = False
        ok, msg = is_coder_cli_available()
        self.assertFalse(ok)
        self.assertIn("disabled", msg)

    @patch("agent.coder_cli.runner._run_process")
    @patch("agent.coder_cli.runner.resolve_cli_binary")
    @patch("agent.coder_cli.runner.is_coder_cli_available")
    @patch("agent.coder_cli.runner.get_settings")
    def test_run_coder_cli_success(
        self, mock_settings, mock_available, mock_binary, mock_run
    ) -> None:
        mock_settings.return_value.coder_cli_enabled = True
        mock_settings.return_value.coder_cli_binary = "opencode"
        mock_settings.return_value.coder_cli_model = ""
        mock_settings.return_value.default_model = "gpt-4o-mini"
        mock_settings.return_value.coder_cli_output_format = "json"
        mock_settings.return_value.coder_cli_extra_args = ""
        mock_settings.return_value.coder_cli_timeout = 60
        mock_settings.return_value.resolve_workspace.return_value = Path(".")
        mock_available.return_value = (True, "ok")
        mock_binary.return_value = "/usr/bin/opencode"
        mock_run.return_value = (
            True,
            json.dumps({"status": "done", "summary": "Done", "files_changed": ["a.py"]}),
            0,
        )
        ok, output, code = run_coder_cli(task="fix bug", memory=None)
        self.assertTrue(ok)
        self.assertEqual(code, 0)

    @patch("agent.coder_cli.runner.subprocess.Popen")
    @patch("agent.coder_cli.runner.get_settings")
    def test_run_process_cancelled(self, mock_settings, mock_popen) -> None:
        from agent.coder_cli.runner import _run_process

        mock_settings.return_value.resolve_workspace.return_value = Path(".")
        proc = MagicMock()
        proc.poll.side_effect = [None, None, 0]
        proc.communicate.return_value = ("ok", "")
        proc.returncode = 0
        mock_popen.return_value = proc

        memory = TaskMemory()
        memory.cancel_event = threading.Event()
        memory.cancel_event.set()

        ok, output, _ = _run_process(["opencode", "-p", "x"], cwd=Path("."), timeout=30, memory=memory)
        self.assertFalse(ok)
        self.assertEqual(output, "Cancelled")


class TestCoderCliAuthSync(unittest.TestCase):
    def test_sync_writes_auth_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            auth_path = Path(tmp) / "auth.json"
            with patch("agent.coder_cli.auth_sync._auth_file_path", return_value=auth_path):
                with patch("agent.coder_cli.auth_sync._global_config_path") as mock_cfg:
                    mock_cfg.return_value = Path(tmp) / "config.json"
                    settings = Settings(deepseek_api_key="sk-test", default_model="deepseek/deepseek-chat")
                    sync_coder_cli_credentials(settings)
            data = json.loads(auth_path.read_text(encoding="utf-8"))
            self.assertEqual(data["deepseek"]["key"], "sk-test")


class TestCoderSubagentIntegration(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    @patch("agent.coder_cli.runner.run_coder_cli")
    @patch("agent.coder_cli.runner.is_coder_cli_available")
    @patch("agent.multi.runner.get_settings")
    def test_execute_subagent_coder_cli_skips_agent_loop(
        self, mock_settings, mock_available, mock_run
    ) -> None:
        mock_settings.return_value.subagent_max_depth = 2
        mock_settings.return_value.tool_result_max_chars = 400
        mock_settings.return_value.trace_enabled = False
        mock_settings.return_value.coder_cli_enabled = True
        mock_available.return_value = (True, "ok")
        mock_run.return_value = (
            True,
            json.dumps({"status": "done", "summary": "Built feature", "files_changed": ["x.py"]}),
            0,
        )

        parent = TaskMemory()
        with patch("agent.loop.AgentLoop") as mock_loop_cls:
            result, _buffer, _sub = _execute_subagent(
                task="implement feature",
                role="coder",
                parent_memory=parent,
            )
        mock_loop_cls.assert_not_called()
        self.assertTrue(result.success)
        self.assertEqual(result.role, "coder")


if __name__ == "__main__":
    unittest.main()
