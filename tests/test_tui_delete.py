import unittest
from unittest.mock import MagicMock, PropertyMock, patch

from agent.cli.tui.screens import ConversationPickerScreen, DeleteConfirmScreen


class TestTuiDeleteFlow(unittest.TestCase):
    @patch.object(ConversationPickerScreen, "_reload_sessions")
    @patch("agent.cli.tui.screens.delete_session")
    def test_delete_current_session_stays_on_picker(
        self, mock_delete, mock_reload
    ) -> None:
        mock_app = MagicMock()
        with patch.object(
            ConversationPickerScreen,
            "app",
            new_callable=PropertyMock,
            return_value=mock_app,
        ):
            screen = ConversationPickerScreen(current_session_id="sess-1")
            screen._sessions = [
                {"id": "sess-1", "title": "Current", "updated_at": 1.0},
                {"id": "sess-2", "title": "Other", "updated_at": 2.0},
            ]

            option_list = MagicMock()
            option_list.highlighted = 0
            with patch.object(screen, "query_one", return_value=option_list):
                screen.action_delete_selected()

            on_confirm = mock_app.push_screen.call_args[0][1]
            on_confirm(True)

        mock_delete.assert_called_once_with("sess-1")
        mock_app.dismiss.assert_not_called()
        self.assertIsNone(screen.current_session_id)
        mock_reload.assert_called_once()

    @patch.object(ConversationPickerScreen, "_reload_sessions")
    @patch("agent.cli.tui.screens.delete_session")
    def test_delete_other_session_stays_on_picker(
        self, mock_delete, mock_reload
    ) -> None:
        mock_app = MagicMock()
        with patch.object(
            ConversationPickerScreen,
            "app",
            new_callable=PropertyMock,
            return_value=mock_app,
        ):
            screen = ConversationPickerScreen(current_session_id="sess-1")
            screen._sessions = [
                {"id": "sess-1", "title": "Current", "updated_at": 1.0},
                {"id": "sess-2", "title": "Other", "updated_at": 2.0},
            ]

            option_list = MagicMock()
            option_list.highlighted = 1
            with patch.object(screen, "query_one", return_value=option_list):
                screen.action_delete_selected()

            on_confirm = mock_app.push_screen.call_args[0][1]
            on_confirm(True)

        mock_delete.assert_called_once_with("sess-2")
        mock_app.dismiss.assert_not_called()
        self.assertEqual(screen.current_session_id, "sess-1")


if __name__ == "__main__":
    unittest.main()
