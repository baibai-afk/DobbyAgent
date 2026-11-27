from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner

from agent.cli import app
from agent.config import reset_settings
from agent.memory import TaskMemory
from agent.session_store import create_session, init_db, list_sessions, save_session


class TestSessionCli(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        self.runner = CliRunner()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name)

        # session_store binds get_settings at import time, so patch the module itself;
        # patching agent.config.get_settings would leave the real workspace DB in use.
        patcher = patch("agent.session_store.get_settings")
        self.mock_get_settings = patcher.start()
        self.addCleanup(patcher.stop)
        settings = self.mock_get_settings.return_value
        settings.resolve_workspace.return_value = self.workspace

        init_db()
        self.session_a = create_session("Alpha task")
        self.session_b = create_session("Beta task")
        # Empty shells are intentionally hidden from `sessions list`; give each one a
        # message so it counts as a real conversation.
        for session_id, title in ((self.session_a, "Alpha task"), (self.session_b, "Beta task")):
            memory = TaskMemory(session_id=session_id, title=title)
            memory.add_user_message(title.lower())
            save_session(memory)

    def test_sessions_list(self) -> None:
        result = self.runner.invoke(app, ["sessions", "list"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("Alpha task", result.stdout)
        self.assertIn("Beta task", result.stdout)

    def test_sessions_delete_by_prefix(self) -> None:
        prefix = self.session_a[:8]
        result = self.runner.invoke(app, ["sessions", "delete", prefix, "-y"])
        self.assertEqual(result.exit_code, 0)
        remaining = [s["id"] for s in list_sessions()]
        self.assertNotIn(self.session_a, remaining)
        self.assertIn(self.session_b, remaining)

    def test_resolve_session_id_ambiguous(self) -> None:
        from unittest.mock import patch

        from agent.session_store import resolve_session_id

        with patch(
            "agent.session_store.list_sessions",
            return_value=[{"id": "abc123"}, {"id": "abc456"}],
        ):
            with self.assertRaises(ValueError):
                resolve_session_id("abc")


if __name__ == "__main__":
    unittest.main()
