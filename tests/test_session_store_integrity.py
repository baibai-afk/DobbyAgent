"""Session store integrity: child rows must never outlive their parent session.

Regression guard for the ``sqlite3.IntegrityError: UNIQUE constraint failed:
session_meta.session_id`` crash. The schema declares ``ON DELETE CASCADE``, but
SQLite only enforces it when ``PRAGMA foreign_keys`` is enabled, so deleting a
session used to leave orphaned ``messages`` / ``events`` / ``session_meta`` rows
behind. Re-registering the same session id then failed on the ``session_meta``
primary key.
"""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from agent import session_store
from agent.memory import TaskMemory


def _connect(path: Path) -> closing:
    """Raw connection; ``with sqlite3.connect()`` does not close on exit."""
    return closing(sqlite3.connect(path))


class SessionStoreIntegrityTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db = self.tmp / "sessions.db"
        self._patcher = patch.object(session_store, "_db_path", lambda: self.db)
        self._patcher.start()
        session_store.init_db()

    def tearDown(self) -> None:
        self._patcher.stop()
        self._tmp.cleanup()

    def _orphan_counts(self) -> dict[str, int]:
        with _connect(self.db) as conn:
            return {
                table: conn.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE session_id NOT IN (SELECT id FROM sessions)"
                ).fetchone()[0]
                for table in ("messages", "events", "session_meta")
            }

    def _write_legacy_orphans(self, session_id: str) -> None:
        """Simulate a pre-fix database: children present, parent row gone."""
        with _connect(self.db) as conn:
            conn.execute("PRAGMA foreign_keys=OFF")
            conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            conn.execute(
                "INSERT OR REPLACE INTO session_meta (session_id, subtasks, tool_failures) "
                "VALUES (?, '[]', '{}')",
                (session_id,),
            )
            conn.execute(
                "INSERT INTO messages (session_id, idx, payload) VALUES (?, 0, ?)",
                (session_id, json.dumps({"role": "user", "content": "hi"})),
            )
            conn.commit()

    def test_delete_session_removes_children(self) -> None:
        sid = session_store.create_session("doomed")
        memory = session_store.load_session(sid) or TaskMemory(session_id=sid)
        memory.add_user_message("hello")
        session_store.save_session(memory, force=True)

        session_store.delete_session(sid)

        self.assertEqual(self._orphan_counts(), {"messages": 0, "events": 0, "session_meta": 0})

    def test_purge_empty_sessions_removes_children(self) -> None:
        sid = session_store.create_session("empty draft")
        # Backdate so the grace period does not protect it.
        with _connect(self.db) as conn:
            conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (0.0, sid),
            )
            conn.commit()

        removed = session_store.purge_empty_sessions()

        self.assertEqual(removed, 1)
        self.assertEqual(self._orphan_counts(), {"messages": 0, "events": 0, "session_meta": 0})

    def test_register_draft_session_survives_legacy_orphan_meta(self) -> None:
        sid = "sess-legacy-orphan"
        self._write_legacy_orphans(sid)

        # Used to raise sqlite3.IntegrityError on the session_meta primary key.
        session_store.register_draft_session(sid, "草稿")

        with _connect(self.db) as conn:
            row = conn.execute("SELECT title FROM sessions WHERE id = ?", (sid,)).fetchone()
        self.assertIsNotNone(row)

    def test_init_db_repairs_legacy_orphans_once(self) -> None:
        sid = session_store.create_session("legacy")
        self._write_legacy_orphans(sid)
        self.assertNotEqual(
            self._orphan_counts(), {"messages": 0, "events": 0, "session_meta": 0}
        )
        # Reset the one-off marker so the repair path runs again for this file.
        with _connect(self.db) as conn:
            conn.execute("PRAGMA user_version = 0")
            conn.commit()

        session_store.init_db()

        self.assertEqual(self._orphan_counts(), {"messages": 0, "events": 0, "session_meta": 0})

    def test_save_session_empty_does_not_strand_meta(self) -> None:
        sid = session_store.create_session("shell")
        session_store.save_session(TaskMemory(session_id=sid), force=True)

        with _connect(self.db) as conn:
            sessions = conn.execute("SELECT COUNT(*) FROM sessions WHERE id = ?", (sid,)).fetchone()[0]
            metas = conn.execute(
                "SELECT COUNT(*) FROM session_meta WHERE session_id = ?", (sid,)
            ).fetchone()[0]
        self.assertEqual((sessions, metas), (0, 0))


if __name__ == "__main__":
    unittest.main()
