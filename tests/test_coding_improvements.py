from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.memory import TaskMemory
from agent.prompts import build_system_prompt
from agent.prompts.workspace_rules import load_workspace_rules_section
from agent.tools.edit import EditFileTool
from agent.tools.file import ReadFileTool, WriteFileTool


class TestWorkspaceRules(unittest.TestCase):
    def test_load_agents_md(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "AGENTS.md").write_text("Use tabs, not spaces.", encoding="utf-8")
            section = load_workspace_rules_section(root)
            self.assertIn("Workspace rules", section)
            self.assertIn("Use tabs, not spaces.", section)

    @patch("agent.prompts.get_settings")
    @patch("agent.prompts.load_workspace_rules_section")
    def test_build_system_prompt_includes_coding_section(
        self, mock_rules: unittest.mock.MagicMock, mock_settings: unittest.mock.MagicMock
    ) -> None:
        mock_settings.return_value.resolve_workspace.return_value = Path("/tmp/ws")
        mock_rules.return_value = "\nWorkspace rules (must follow):\n### AGENTS.md\nBe careful.\n"

        prompt = build_system_prompt()

        self.assertIn("Code writing (follow strictly", prompt)
        self.assertIn("Root cause before patch", prompt)
        self.assertIn("Reuse before rewrite", prompt)
        self.assertIn("Self-review the diff", prompt)
        self.assertIn("Be careful.", prompt)


class TestReadBeforeEdit(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.memory = TaskMemory()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    @patch("agent.tools.file.get_settings")
    def test_edit_without_read_warns(self, mock_file_settings) -> None:
        mock_file_settings.return_value.resolve_workspace.return_value = self.root

        path = self.root / "sample.py"
        path.write_text("value = 1\n", encoding="utf-8")

        edit = EditFileTool()
        result = edit.run(
            path="sample.py",
            old_string="value = 1",
            new_string="value = 2",
            memory=self.memory,
        )
        self.assertTrue(result.success)
        self.assertIn("WARNING", result.output)
        self.assertEqual(path.read_text(encoding="utf-8"), "value = 2\n")

    @patch("agent.tools.file.get_settings")
    def test_read_then_edit_no_warning(self, mock_settings) -> None:
        mock_settings.return_value.resolve_workspace.return_value = self.root

        path = self.root / "sample.py"
        path.write_text("value = 1\n", encoding="utf-8")

        read = ReadFileTool()
        read.run(path="sample.py", memory=self.memory)

        edit = EditFileTool()
        result = edit.run(
            path="sample.py",
            old_string="value = 1",
            new_string="value = 2",
            memory=self.memory,
        )
        self.assertTrue(result.success)
        self.assertNotIn("WARNING", result.output)

    @patch("agent.tools.file.get_settings")
    def test_new_write_file_skips_read_warning(self, mock_settings) -> None:
        mock_settings.return_value.resolve_workspace.return_value = self.root

        write = WriteFileTool()
        result = write.run(path="new.py", content="print('hi')\n", memory=self.memory)
        self.assertTrue(result.success)
        self.assertNotIn("WARNING", result.output)


if __name__ == "__main__":
    unittest.main()
