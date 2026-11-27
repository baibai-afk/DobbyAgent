import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent import session_store
from agent.memory import AgentEvent, TaskMemory
from agent.session_store import (
    create_session,
    init_db,
    list_sessions,
    load_session,
    purge_empty_sessions,
    save_session,
    session_has_content,
)


class TestEmptySessionGuard(unittest.TestCase):
    """Runs against a throwaway database.

    This class asserts on the *whole* session list (``list_sessions() == []``),
    so it used to truncate the shared ``<workspace>/.agent/sessions.db`` in
    ``setUp`` — which wiped the developer's real session history on every test
    run.  Pointing the store at a temp file keeps the assertions deterministic
    without touching the real database.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Path(self._tmp.name) / "sessions.db"
        self._patcher = patch.object(session_store, "_db_path", lambda: self.db)
        self._patcher.start()
        init_db()

    def tearDown(self) -> None:
        self._patcher.stop()
        self._tmp.cleanup()

    def test_session_has_content_requires_user_message(self) -> None:
        memory = TaskMemory(session_id="s1")
        self.assertFalse(session_has_content(memory))
        memory.messages.append({"role": "user", "content": "hello"})
        self.assertTrue(session_has_content(memory))

    def test_save_session_skips_empty(self) -> None:
        memory = TaskMemory(session_id=create_session("empty"))
        save_session(memory, force=True)
        self.assertIsNone(load_session(memory.session_id))
        self.assertEqual(list_sessions(), [])

    def test_save_session_persists_with_user_message(self) -> None:
        memory = TaskMemory(session_id=create_session("task"))
        memory.messages.append({"role": "user", "content": "hello"})
        save_session(memory, force=True)
        loaded = load_session(memory.session_id)
        self.assertIsNotNone(loaded)
        self.assertEqual(len(list_sessions()), 1)

    def test_purge_empty_sessions(self) -> None:
        sid = create_session("orphan")
        # Fresh empty drafts survive briefly so Desktop can reopen them after refresh.
        self.assertEqual(purge_empty_sessions(), 0)
        self.assertIsNotNone(load_session(sid))
        # Past the grace window an empty session is removed.
        removed = purge_empty_sessions(grace_seconds=0.0)
        self.assertGreaterEqual(removed, 1)
        self.assertIsNone(load_session(sid))

    def test_events_count_as_content(self) -> None:
        memory = TaskMemory(session_id=create_session("evt"))
        memory.events.append(AgentEvent(type="final", content="done", metadata={}))
        save_session(memory, force=True)
        self.assertIsNotNone(load_session(memory.session_id))


if __name__ == "__main__":
    unittest.main()
