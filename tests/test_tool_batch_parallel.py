import unittest
from unittest.mock import patch

from agent.config import reset_settings
from agent.tool_batch import collect_parallel_batch


def _call(name: str, **args: object) -> dict:
    return {"id": f"{name}-{len(args)}", "name": name, "arguments": args}


class TestParallelBatch(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def _collect(self, calls, start=0, *, approval=False):
        with patch("agent.tool_batch.requires_approval", return_value=approval):
            return collect_parallel_batch(calls, start)

    def test_read_only_run_batches(self) -> None:
        calls = [
            _call("read_file", path="a.py"),
            _call("read_file", path="b.py"),
            _call("list_directory", path="."),
        ]
        batch, index = self._collect(calls)
        self.assertEqual(len(batch), 3)
        self.assertEqual(index, 3)

    def test_writes_to_distinct_files_batch(self) -> None:
        calls = [
            _call("write_file", path="a.py", content="x"),
            _call("edit_file", path="b.py", old_string="1", new_string="2"),
            _call("write_file", path="c/d.py", content="y"),
        ]
        batch, index = self._collect(calls)
        self.assertEqual(len(batch), 3)
        self.assertEqual(index, 3)

    def test_same_file_serialized(self) -> None:
        calls = [
            _call("write_file", path="a.py", content="x"),
            _call("edit_file", path="a.py", old_string="x", new_string="y"),
        ]
        batch, index = self._collect(calls)
        self.assertEqual(len(batch), 1)
        self.assertEqual(index, 1)

    def test_path_normalization_backslash(self) -> None:
        calls = [
            _call("write_file", path="a\\b.py", content="x"),
            _call("write_file", path="a/b.py", content="y"),
        ]
        batch, _index = self._collect(calls)
        self.assertEqual(len(batch), 1)

    def test_reads_and_writes_not_mixed(self) -> None:
        calls = [
            _call("read_file", path="a.py"),
            _call("write_file", path="b.py", content="x"),
        ]
        batch, index = self._collect(calls)
        self.assertEqual(len(batch), 1)
        self.assertEqual(batch[0]["name"], "read_file")
        self.assertEqual(index, 1)

    def test_write_needing_approval_is_alone(self) -> None:
        calls = [
            _call("write_file", path="a.py", content="x"),
            _call("write_file", path="b.py", content="y"),
        ]
        batch, index = self._collect(calls, approval=True)
        self.assertEqual(len(batch), 1)
        self.assertEqual(index, 1)

    def test_unknown_path_serializes(self) -> None:
        calls = [
            _call("write_file", content="x"),
            _call("write_file", path="b.py", content="y"),
        ]
        batch, index = self._collect(calls)
        self.assertEqual(len(batch), 1)
        self.assertEqual(index, 1)


if __name__ == "__main__":
    unittest.main()
