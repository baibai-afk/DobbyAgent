import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.tools.base import ToolResult
from agent.tools.verify_project import VerifyProjectTool, detect_verify_command


class TestVerifyProject(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_detect_pytest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
            self.assertEqual(detect_verify_command(root), "python -m pytest")

    def test_detect_npm(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text("{}", encoding="utf-8")
            self.assertEqual(detect_verify_command(root), "npm test --if-present")

    def test_detect_cargo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Cargo.toml").write_text("[package]\nname='x'\n", encoding="utf-8")
            self.assertEqual(detect_verify_command(root), "cargo test")

    @patch("agent.tools.verify_project.RunCommandTool")
    @patch("agent.tools.verify_project.get_settings")
    def test_run_returns_structured_json(self, mock_settings, mock_shell_cls) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
            mock_settings.return_value.resolve_workspace.return_value = root
            mock_shell_cls.return_value.run.return_value = ToolResult(
                success=True,
                output="ok\n[exit_code] 0",
            )
            tool = VerifyProjectTool()
            result = tool.run(memory=None)
            self.assertTrue(result.success)
            payload = json.loads(result.output)
            self.assertTrue(payload["passed"])
            self.assertEqual(payload["command"], "python -m pytest")
            self.assertEqual(payload["exit_code"], 0)

    @patch("agent.tools.verify_project.get_settings")
    def test_run_requires_explicit_command_when_unknown(self, mock_settings) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mock_settings.return_value.resolve_workspace.return_value = Path(tmp)
            tool = VerifyProjectTool()
            result = tool.run(memory=None)
            self.assertFalse(result.success)
            self.assertIn("Could not detect", result.output)


if __name__ == "__main__":
    unittest.main()
