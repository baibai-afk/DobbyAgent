import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.memory import AgentEvent, TaskMemory
from agent.session_store import init_db, load_session, save_session


class TestIncrementalSave(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_append_only_new_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.session_store.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace

                mem = TaskMemory(session_id="sess-1", title="Test")
                mem.add_user_message("hello")
                mem.record_event(AgentEvent(type="thought", content="hi", metadata={}))

                save_session(mem)
                self.assertEqual(mem.saved_message_count, 1)
                self.assertEqual(mem.saved_event_count, 1)

                mem.add_assistant_message(content="answer")
                mem.record_event(AgentEvent(type="final", content="done", metadata={}))

                save_session(mem)
                loaded = load_session("sess-1")
                assert loaded is not None
                self.assertEqual(len(loaded.messages), 2)
                self.assertEqual(len(loaded.events), 2)
                self.assertEqual(loaded.events[-1].type, "final")


if __name__ == "__main__":
    unittest.main()
