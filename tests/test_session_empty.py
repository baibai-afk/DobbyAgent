import unittest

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
    def setUp(self) -> None:
        from agent.config import get_settings

        init_db()
        with __import__("agent.session_store", fromlist=["_db"])._db() as conn:
            conn.execute("DELETE FROM sessions")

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
        removed = purge_empty_sessions()
        self.assertGreaterEqual(removed, 1)
        self.assertIsNone(load_session(sid))

    def test_events_count_as_content(self) -> None:
        memory = TaskMemory(session_id=create_session("evt"))
        memory.events.append(AgentEvent(type="final", content="done", metadata={}))
        save_session(memory, force=True)
        self.assertIsNotNone(load_session(memory.session_id))


if __name__ == "__main__":
    unittest.main()
