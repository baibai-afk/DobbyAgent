import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.approval import DANGEROUS_TOOLS, PARALLEL_SAFE_TOOLS, READONLY_TOOLS, requires_approval
from agent.config import reset_settings
from agent.db.sqlite_runner import run_sql
from agent.tools.sqlite_tools import ExecuteSqliteTool, QuerySqliteTool


class TestSqliteRunner(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db_path = self.root / "test.db"
        conn = sqlite3.connect(self.db_path)
        conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute("INSERT INTO items (name) VALUES ('alpha'), ('beta')")
        conn.commit()
        conn.close()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _patch_workspace(self):
        return patch("agent.tools.file.get_settings")

    def test_query_returns_table(self) -> None:
        with self._patch_workspace() as mock_settings:
            mock_settings.return_value.resolve_workspace.return_value = self.root.resolve()
            with patch("agent.db.sqlite_runner.get_settings") as runner_settings:
                runner_settings.return_value.sqlite_max_rows = 200
                runner_settings.return_value.sqlite_query_timeout = 30
                output = run_sql("test.db", "SELECT id, name FROM items ORDER BY id", readonly=True)
        self.assertIn("alpha", output)
        self.assertIn("beta", output)

    def test_query_rejects_write(self) -> None:
        with self._patch_workspace() as mock_settings:
            mock_settings.return_value.resolve_workspace.return_value = self.root.resolve()
            with patch("agent.db.sqlite_runner.get_settings") as runner_settings:
                runner_settings.return_value.sqlite_max_rows = 200
                runner_settings.return_value.sqlite_query_timeout = 30
                with self.assertRaises(ValueError):
                    run_sql("test.db", "DELETE FROM items", readonly=True)

    def test_execute_write(self) -> None:
        with self._patch_workspace() as mock_settings:
            mock_settings.return_value.resolve_workspace.return_value = self.root.resolve()
            with patch("agent.db.sqlite_runner.get_settings") as runner_settings:
                runner_settings.return_value.sqlite_max_rows = 200
                runner_settings.return_value.sqlite_query_timeout = 30
                output = run_sql("test.db", "UPDATE items SET name='gamma' WHERE id=1", readonly=False)
        self.assertIn("OK", output)

    def test_rejects_multi_statement(self) -> None:
        with self._patch_workspace() as mock_settings:
            mock_settings.return_value.resolve_workspace.return_value = self.root.resolve()
            with patch("agent.db.sqlite_runner.get_settings") as runner_settings:
                runner_settings.return_value.sqlite_max_rows = 200
                runner_settings.return_value.sqlite_query_timeout = 30
                with self.assertRaises(ValueError):
                    run_sql("test.db", "SELECT 1; SELECT 2", readonly=True)

    def test_rejects_path_escape(self) -> None:
        with self._patch_workspace() as mock_settings:
            mock_settings.return_value.resolve_workspace.return_value = self.root.resolve()
            with patch("agent.db.sqlite_runner.get_settings") as runner_settings:
                runner_settings.return_value.sqlite_max_rows = 200
                runner_settings.return_value.sqlite_query_timeout = 30
                with self.assertRaises(PermissionError):
                    run_sql("../outside.db", "SELECT 1", readonly=True)

    def test_tools_integration(self) -> None:
        with patch("agent.tools.sqlite_tools.run_sql") as mock_run:
            mock_run.return_value = "ok"
            query = QuerySqliteTool().run(path="test.db", sql="SELECT 1")
            execute = ExecuteSqliteTool().run(path="test.db", sql="INSERT INTO items(name) VALUES('x')")
        self.assertTrue(query.success)
        self.assertTrue(execute.success)

    def test_approval_classification(self) -> None:
        self.assertIn("query_sqlite", READONLY_TOOLS)
        self.assertIn("query_sqlite", PARALLEL_SAFE_TOOLS)
        self.assertIn("execute_sqlite", DANGEROUS_TOOLS)
        self.assertTrue(requires_approval("execute_sqlite", require_approval=True))
        self.assertFalse(requires_approval("query_sqlite", require_approval=True))


if __name__ == "__main__":
    unittest.main()
