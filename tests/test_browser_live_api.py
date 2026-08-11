import unittest
from unittest.mock import MagicMock, patch

from agent.memory import TaskMemory


class TestBrowserLiveApi(unittest.TestCase):
    @patch("agent.desktop.routes_sessions.get_live_browser_state")
    @patch("agent.desktop.routes_sessions._load_memory")
    def test_browser_state_inactive(self, mock_load, mock_state) -> None:
        from fastapi.testclient import TestClient
        from agent.desktop.api import create_app

        mock_load.return_value = TaskMemory(session_id="sess-live-1")
        mock_state.return_value = None

        client = TestClient(create_app())
        res = client.get("/api/sessions/sess-live-1/browser")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertFalse(body["active"])

    @patch("agent.desktop.routes_sessions.user_navigate")
    @patch("agent.desktop.routes_sessions._load_memory")
    def test_browser_navigate(self, mock_load, mock_nav) -> None:
        from fastapi.testclient import TestClient
        from agent.desktop.api import create_app

        mock_load.return_value = TaskMemory(session_id="sess-live-2")
        mock_nav.return_value = {
            "active": True,
            "session_id": "sess-live-2",
            "url": "https://example.com",
            "title": "Example",
            "screenshot": "abc",
        }

        client = TestClient(create_app())
        res = client.post(
            "/api/sessions/sess-live-2/browser/navigate",
            json={"url": "https://example.com"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()["active"])
        mock_nav.assert_called_once()


if __name__ == "__main__":
    unittest.main()
