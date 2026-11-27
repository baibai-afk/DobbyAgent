import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.memory import TaskMemory
from agent.session_store import init_db, load_session, save_session


class TestSessionCustomization(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_prompt_profile_and_output_format_persist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.session_store.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace

                mem = TaskMemory(session_id="sess-custom", title="Custom")
                mem.prompt_profile = "analyst"
                mem.output_format = "json"
                mem.add_user_message("hello")

                save_session(mem)
                loaded = load_session("sess-custom")
                assert loaded is not None
                self.assertEqual(loaded.prompt_profile, "analyst")
                self.assertEqual(loaded.output_format, "json")

                mem.output_format = "table"
                save_session(mem)
                reloaded = load_session("sess-custom")
                assert reloaded is not None
                self.assertEqual(reloaded.output_format, "table")

    def test_null_customization_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.session_store.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace

                mem = TaskMemory(session_id="sess-plain", title="Plain")
                # Sessions without any conversation content are intentionally dropped,
                # so add a message before asserting the customisation fields stay null.
                mem.add_user_message("hello")
                save_session(mem)
                loaded = load_session("sess-plain")
                assert loaded is not None
                self.assertIsNone(loaded.prompt_profile)
                self.assertIsNone(loaded.output_format)


if __name__ == "__main__":
    unittest.main()
