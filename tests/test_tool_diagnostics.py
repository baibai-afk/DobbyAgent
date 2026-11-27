import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.tools.base import ToolRegistry, Tool, ToolResult
from agent.tools.diagnostics import classify, diagnose_tool_failure
from agent.tool_runner import _execute_one


class TestClassify(unittest.TestCase):
    def test_command_not_found(self) -> None:
        self.assertEqual(
            classify("'python3' is not recognized as an internal or external command"),
            "command_not_found",
        )
        self.assertEqual(classify("bash: foo: command not found"), "command_not_found")

    def test_file_not_found(self) -> None:
        self.assertEqual(classify("FileNotFoundError: no such file or directory"), "file_not_found")

    def test_edit_anchor_missing(self) -> None:
        self.assertEqual(
            classify("old_string not found in file"), "edit_anchor_missing"
        )

    def test_permission_and_timeout(self) -> None:
        self.assertEqual(classify("Permission denied: 'x'"), "permission_denied")
        self.assertEqual(classify("Command timed out after 30s"), "timeout")

    def test_read_before_edit(self) -> None:
        self.assertEqual(
            classify("File has not been read yet. Read it before editing."),
            "read_before_edit",
        )

    def test_unknown(self) -> None:
        self.assertEqual(classify("something totally unexpected"), "unknown")
        self.assertEqual(classify(""), "unknown")


class TestDiagnosisRetry(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    @patch("agent.tools.diagnostics.shutil.which")
    def test_command_alias_retry_when_alternative_exists(self, mock_which) -> None:
        mock_which.side_effect = lambda name: "/usr/bin/python" if name == "python" else None
        diag = diagnose_tool_failure(
            "run_command",
            {"command": "python3 scripts/build.py --fast"},
            "'python3' is not recognized as an internal or external command",
        )
        self.assertIsNotNone(diag)
        assert diag is not None
        self.assertEqual(diag.code, "command_not_found")
        self.assertIsNotNone(diag.retry_arguments)
        assert diag.retry_arguments is not None
        self.assertEqual(diag.retry_arguments["command"], "python scripts/build.py --fast")

    @patch("agent.tools.diagnostics.shutil.which", return_value=None)
    def test_no_retry_when_no_alternative_on_path(self, _mock_which) -> None:
        diag = diagnose_tool_failure(
            "run_command",
            {"command": "python3 x.py"},
            "command not found",
        )
        self.assertIsNotNone(diag)
        assert diag is not None
        self.assertIsNone(diag.retry_arguments)

    def test_unique_basename_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src" / "pkg").mkdir(parents=True)
            target = root / "src" / "pkg" / "config.py"
            target.write_text("x = 1\n", encoding="utf-8")
            diag = diagnose_tool_failure(
                "read_file",
                {"path": "config.py"},
                "FileNotFoundError: no such file or directory: 'config.py'",
                workspace=root,
            )
        self.assertIsNotNone(diag)
        assert diag is not None
        assert diag.retry_arguments is not None
        self.assertEqual(diag.retry_arguments["path"], "src/pkg/config.py")

    def test_ambiguous_basename_reports_candidates_without_retry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a").mkdir()
            (root / "b").mkdir()
            (root / "a" / "config.py").write_text("1\n", encoding="utf-8")
            (root / "b" / "config.py").write_text("2\n", encoding="utf-8")
            diag = diagnose_tool_failure(
                "read_file",
                {"path": "config.py"},
                "no such file or directory",
                workspace=root,
            )
        self.assertIsNotNone(diag)
        assert diag is not None
        self.assertIsNone(diag.retry_arguments)
        self.assertIn("Ambiguous", diag.render())

    def test_unknown_error_returns_none(self) -> None:
        self.assertIsNone(
            diagnose_tool_failure("read_file", {"path": "a"}, "weird unexplained failure")
        )


class _FailingRunCommand(Tool):
    """Minimal stand-in that fails once then succeeds after the command is rewritten."""

    name = "run_command"
    description = "test double"

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def parameters_schema(self) -> dict:
        return {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}

    def run(self, command: str = "", **_: object) -> ToolResult:
        self.calls.append({"command": command})
        if command.startswith("python3"):
            return ToolResult(
                success=False,
                output="'python3' is not recognized as an internal or external command",
            )
        return ToolResult(success=True, output="ran ok")


class TestExecuteOneSelfHeal(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    @patch("agent.tools.diagnostics.shutil.which")
    def test_self_heal_rewrites_and_succeeds(self, mock_which) -> None:
        mock_which.side_effect = lambda name: "/usr/bin/python" if name == "python" else None
        from agent.memory import TaskMemory

        tool = _FailingRunCommand()
        registry = ToolRegistry()
        registry.register(tool)
        mem = TaskMemory()

        executed = _execute_one(
            {"id": "c1", "name": "run_command", "arguments": {"command": "python3 x.py"}},
            registry,
            mem,
        )
        self.assertTrue(executed.result.success, executed.result.output)
        self.assertEqual([c["command"] for c in tool.calls], ["python3 x.py", "python x.py"])
        self.assertIn("[diagnosis]", executed.result.output)
        self.assertIn("auto-retry", executed.result.output)

    def test_failure_without_heal_gets_diagnosis_only(self) -> None:
        from agent.memory import TaskMemory

        tool = _FailingRunCommand()
        registry = ToolRegistry()
        registry.register(tool)
        mem = TaskMemory()

        with patch("agent.tools.diagnostics.shutil.which", return_value=None):
            executed = _execute_one(
                {"id": "c1", "name": "run_command", "arguments": {"command": "python3 x.py"}},
                registry,
                mem,
            )
        self.assertFalse(executed.result.success)
        self.assertIn("[diagnosis]", executed.result.output)
        self.assertEqual(len(tool.calls), 1)


if __name__ == "__main__":
    unittest.main()
