import time
import unittest
from unittest.mock import MagicMock, patch

from agent.browser.actions import click, screenshot
from agent.browser.session import BrowserSessionManager, _chromium_launch_args, reset_browser_manager
from agent.config import reset_settings


class TestBrowserSessionManager(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        reset_browser_manager()

    def tearDown(self) -> None:
        reset_browser_manager()

    @patch("agent.browser.session._configure_context")
    def test_shared_browser_reused_across_sessions(self, mock_configure) -> None:
        manager = BrowserSessionManager()
        shared_browser = MagicMock()
        shared_browser.is_connected.return_value = True
        context_a = MagicMock()
        context_b = MagicMock()
        page_a = MagicMock()
        page_b = MagicMock()
        shared_browser.new_context.side_effect = [context_a, context_b]
        context_a.new_page.return_value = page_a
        context_b.new_page.return_value = page_b

        with patch.object(manager, "_ensure_browser", return_value=shared_browser):
            first = manager.get_or_create("sess-a")
            second = manager.get_or_create("sess-b")

        self.assertIs(first.browser, shared_browser)
        self.assertIs(second.browser, shared_browser)
        self.assertEqual(shared_browser.new_context.call_count, 2)

    @patch("agent.browser.session._configure_context")
    def test_close_does_not_close_shared_browser(self, mock_configure) -> None:
        manager = BrowserSessionManager()
        shared_browser = MagicMock()
        shared_browser.is_connected.return_value = True
        context = MagicMock()
        page = MagicMock()
        shared_browser.new_context.return_value = context
        context.new_page.return_value = page

        with patch.object(manager, "_ensure_browser", return_value=shared_browser):
            session = manager.get_or_create("sess-close")

        manager.close(session.session_id)
        context.close.assert_called_once()
        shared_browser.close.assert_not_called()

    @patch("agent.browser.session._configure_context")
    def test_block_media_registers_route(self, mock_configure) -> None:
        manager = BrowserSessionManager()
        shared_browser = MagicMock()
        shared_browser.is_connected.return_value = True
        context = MagicMock()
        page = MagicMock()
        shared_browser.new_context.return_value = context
        context.new_page.return_value = page

        with patch.object(manager, "_ensure_browser", return_value=shared_browser):
            manager.get_or_create("sess-route")

        mock_configure.assert_called_once_with(context)

    @patch("agent.browser.session._configure_context")
    def test_idle_sessions_evicted(self, mock_configure) -> None:
        manager = BrowserSessionManager()
        shared_browser = MagicMock()
        shared_browser.is_connected.return_value = True
        context = MagicMock()
        page = MagicMock()
        shared_browser.new_context.return_value = context
        context.new_page.return_value = page

        with patch.object(manager, "_ensure_browser", return_value=shared_browser):
            with patch("agent.browser.session.get_settings") as mock_settings:
                settings = MagicMock()
                settings.browser_idle_timeout_s = 1
                settings.browser_timeout_ms = 30_000
                mock_settings.return_value = settings
                session = manager.get_or_create("idle-sess")
                session.last_used = time.monotonic() - 5
                manager.get_or_create("fresh-sess")

        context.close.assert_called()


class TestBrowserActions(unittest.TestCase):
    def test_screenshot_defaults_to_viewport(self) -> None:
        session = MagicMock()
        session.page.screenshot.return_value = None
        with patch("agent.browser.actions.new_screenshot_path", return_value=__import__("pathlib").Path("/tmp/x.png")):
            screenshot(session)
        session.page.screenshot.assert_called_once()
        self.assertFalse(session.page.screenshot.call_args.kwargs.get("full_page"))

    def test_click_uses_locator_wait_and_click(self) -> None:
        session = MagicMock()
        locator = MagicMock()
        session.page.locator.return_value.first = locator
        with patch("agent.browser.actions.get_settings") as mock_settings:
            mock_settings.return_value.browser_timeout_ms = 30_000
            click(session, "#btn")
        session.page.locator.assert_called_once_with("#btn")
        locator.wait_for.assert_called_once()
        locator.click.assert_called_once()


class TestChromiumLaunchArgs(unittest.TestCase):
    def test_headed_windows_starts_minimized(self) -> None:
        with patch("agent.browser.session.sys.platform", "win32"):
            args = _chromium_launch_args(headless=False)
        self.assertIn("--start-minimized", args)

    def test_headless_omits_minimized(self) -> None:
        with patch("agent.browser.session.sys.platform", "win32"):
            args = _chromium_launch_args(headless=True)
        self.assertNotIn("--start-minimized", args)


if __name__ == "__main__":
    unittest.main()
