import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import Settings, reset_settings, update_settings
from agent.env_sync import sync_env_file


class TestEnvSync(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_sync_env_file_writes_api_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text("OTHER=1\n", encoding="utf-8")
            settings = Settings(
                openai_api_key="sk-test-openai",
                deepseek_api_key="sk-test-deepseek",
                default_model="gpt-4o-mini",
                shell_timeout=120,
            )
            sync_env_file(settings, env_path=env_path)
            text = env_path.read_text(encoding="utf-8")
            self.assertIn("OPENAI_API_KEY=sk-test-openai", text)
            self.assertIn("DEEPSEEK_API_KEY=sk-test-deepseek", text)
            self.assertIn("DEFAULT_MODEL=gpt-4o-mini", text)
            self.assertIn("SHELL_TIMEOUT=120", text)
            self.assertIn("OTHER=1", text)

    @patch("agent.config.save_stored_settings")
    @patch("agent.config.load_stored_settings")
    def test_update_settings_syncs_env(self, mock_load, mock_save) -> None:
        stored: dict = {}

        def capture_save(data, workspace=None):
            stored.clear()
            stored.update(data)

        def read_stored(workspace=None):
            return dict(stored)

        mock_save.side_effect = capture_save
        mock_load.side_effect = read_stored

        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text("", encoding="utf-8")
            with patch("agent.config.Path.cwd", return_value=Path(tmp)):
                with patch.dict("os.environ", {}, clear=False):
                    update_settings({"openai_api_key": "sk-from-ui"})
            text = env_path.read_text(encoding="utf-8")
            self.assertIn("OPENAI_API_KEY=sk-from-ui", text)


if __name__ == "__main__":
    unittest.main()
