import unittest
from unittest.mock import MagicMock, patch

from agent.cli.tui.app import AgentTuiApp
from agent.cli.tui.screens import PromptProfileSelectScreen


class TestTuiPromptProfile(unittest.TestCase):
    def test_profile_screen_default_option(self) -> None:
        screen = PromptProfileSelectScreen(
            [{"name": "analyst", "description": "Analyst profile"}],
            None,
        )
        self.assertEqual(screen.current, "default")

    def test_apply_prompt_profile_updates_memory(self) -> None:
        app = AgentTuiApp.__new__(AgentTuiApp)
        app.memory = MagicMock()
        app.memory.prompt_profile = None
        app.memory.messages = [{"role": "system", "content": "old"}]
        app.agent = MagicMock()
        app.agent.registry = MagicMock()
        app.initial_goal = "test goal"
        app._update_header = MagicMock()
        app._update_meta_line = MagicMock()
        app.notify = MagicMock()

        with patch("agent.cli.tui.app.save_session") as save_session:
            with patch("agent.loop._refresh_system_prompt") as refresh:
                with patch("agent.loop._latest_user_goal", return_value="user goal"):
                    app._apply_prompt_profile("analyst")

        self.assertEqual(app.memory.prompt_profile, "analyst")
        refresh.assert_called_once()
        save_session.assert_called_once_with(app.memory)
        app.notify.assert_called_once()


if __name__ == "__main__":
    unittest.main()
