import threading
import unittest
from unittest.mock import MagicMock, patch

from agent.browser.session import (
    BrowserSessionManager,
    browser_thread_call,
    reset_browser_manager,
)
from agent.config import reset_settings


class TestBrowserThread(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        reset_browser_manager()

    def tearDown(self) -> None:
        reset_browser_manager()

    def test_playwright_ops_run_on_dedicated_thread(self) -> None:
        owner_ids: list[int] = []

        def record_thread() -> int:
            owner_ids.append(threading.get_ident())
            return threading.get_ident()

        browser_thread_call(record_thread)
        browser_thread_call(record_thread)

        self.assertEqual(len(owner_ids), 2)
        self.assertEqual(owner_ids[0], owner_ids[1])
        self.assertNotEqual(owner_ids[0], threading.get_ident())

    @patch("agent.browser.session._configure_context")
    def test_get_or_create_from_worker_thread(self, mock_configure) -> None:
        shared_browser = MagicMock()
        shared_browser.is_connected.return_value = True
        context = MagicMock()
        page = MagicMock()
        shared_browser.new_context.return_value = context
        context.new_page.return_value = page

        def worker() -> str:
            manager = BrowserSessionManager()
            with patch.object(manager, "_ensure_browser", return_value=shared_browser):
                session = manager.get_or_create("worker-sess")
            return session.session_id

        session_id = browser_thread_call(worker)
        self.assertEqual(session_id, "worker-sess")


if __name__ == "__main__":
    unittest.main()
