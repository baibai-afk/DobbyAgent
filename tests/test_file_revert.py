import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.memory import TaskMemory
from agent.tools.edit import EditFileTool
from agent.tools.file import RevertFileTool, WriteFileTool


class TestFileRevert(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.mem = TaskMemory()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _ws(self) -> ExitStack:
        stack = ExitStack()
        for target in ("agent.tools.file.get_settings", "agent.file_snapshots.get_settings"):
            stack.enter_context(
                patch(
                    target,
                    **{"return_value.resolve_workspace.return_value": self.root},
                )
            )
        return stack

    def test_revert_deletes_created_file(self) -> None:
        with self._ws():
            res = WriteFileTool().run(path="new.txt", content="hello", memory=self.mem)
            self.assertTrue(res.success, res.output)
            self.assertTrue((self.root / "new.txt").exists())
            revert = RevertFileTool().run(path="new.txt", memory=self.mem)
        self.assertTrue(revert.success, revert.output)
        self.assertFalse((self.root / "new.txt").exists())

    def test_revert_restores_overwritten_file(self) -> None:
        (self.root / "a.txt").write_text("original\n", encoding="utf-8")
        with self._ws():
            WriteFileTool().run(path="a.txt", content="changed\n", memory=self.mem)
            self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "changed\n")
            revert = RevertFileTool().run(path="a.txt", memory=self.mem)
        self.assertTrue(revert.success, revert.output)
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "original\n")

    def test_revert_after_edit(self) -> None:
        (self.root / "b.txt").write_text("hello world\n", encoding="utf-8")
        with self._ws():
            edit = EditFileTool().run(
                path="b.txt", old_string="world", new_string="there", memory=self.mem
            )
            self.assertTrue(edit.success, edit.output)
            revert = RevertFileTool().run(path="b.txt", memory=self.mem)
        self.assertTrue(revert.success, revert.output)
        self.assertEqual((self.root / "b.txt").read_text(encoding="utf-8"), "hello world\n")

    def test_revert_without_snapshot_fails(self) -> None:
        (self.root / "c.txt").write_text("x\n", encoding="utf-8")
        with self._ws():
            revert = RevertFileTool().run(path="c.txt", memory=self.mem)
        self.assertFalse(revert.success)
        self.assertIn("nothing to revert", revert.output)

    def test_snapshot_is_single_level(self) -> None:
        (self.root / "d.txt").write_text("v1\n", encoding="utf-8")
        with self._ws():
            WriteFileTool().run(path="d.txt", content="v2\n", memory=self.mem)
            WriteFileTool().run(path="d.txt", content="v3\n", memory=self.mem)
            RevertFileTool().run(path="d.txt", memory=self.mem)
            again = RevertFileTool().run(path="d.txt", memory=self.mem)
        # Only the most recent pre-edit state is retained.
        self.assertEqual((self.root / "d.txt").read_text(encoding="utf-8"), "v2\n")
        self.assertFalse(again.success)

    def test_unsafe_path_rejected(self) -> None:
        with self._ws():
            revert = RevertFileTool().run(path="../outside.txt", memory=self.mem)
        self.assertFalse(revert.success)
        self.assertIn("outside workspace", revert.output.lower())


if __name__ == "__main__":
    unittest.main()
