import unittest
from unittest.mock import MagicMock, patch

from agent.approval import (
    browser_page_host,
    browser_trusted_host_allows_interaction,
    requires_approval,
)
from agent.config import reset_settings
from agent.memory import TaskMemory
from agent.multi.roles import mcp_allowed_for_role


class TestBrowserTrustedHosts(unittest.TestCase):
    def setUp(self):
        reset_settings()

    @patch("agent.browser.session.browser_thread_call")
    @patch("agent.browser.session.get_browser_manager")
    def test_browser_page_host_reads_session_url(self, mock_manager, mock_thread_call) -> None:
        session = MagicMock()
        session.last_url = "https://Example.com/path"
        mock_manager.return_value.get.return_value = session
        mock_thread_call.side_effect = lambda fn: fn()

        memory = TaskMemory()
        memory.browser_session_id = "sess-1"
        self.assertEqual(browser_page_host(memory), "example.com")

    @patch("agent.config.get_settings")
    @patch("agent.approval.browser_page_host")
    def test_trusted_host_skips_browser_click_approval(self, mock_host, mock_settings) -> None:
        settings = MagicMock()
        settings.get_browser_trusted_hosts.return_value = ["localhost", "example.com"]
        settings.require_tool_approval = True
        settings.session_trust_approvals = False
        settings.approval_auto_allow_file_edits = False
        settings.http_require_approval = False
        mock_settings.return_value = settings
        mock_host.return_value = "app.example.com"

        memory = TaskMemory()
        self.assertFalse(
            requires_approval(
                "browser_click",
                require_approval=True,
                memory=memory,
            )
        )

    @patch("agent.config.get_settings")
    @patch("agent.approval.browser_page_host")
    def test_untrusted_host_still_requires_approval(self, mock_host, mock_settings) -> None:
        settings = MagicMock()
        settings.get_browser_trusted_hosts.return_value = ["localhost"]
        settings.require_tool_approval = True
        settings.session_trust_approvals = False
        settings.approval_auto_allow_file_edits = False
        settings.http_require_approval = False
        mock_settings.return_value = settings
        mock_host.return_value = "evil.example"

        self.assertTrue(
            requires_approval(
                "browser_click",
                require_approval=True,
                memory=TaskMemory(),
            )
        )

    def test_browser_hover_does_not_use_trusted_bypass(self) -> None:
        self.assertFalse(
            browser_trusted_host_allows_interaction("browser_hover", TaskMemory())
        )


class TestMcpRoleAllowlist(unittest.TestCase):
    def test_explorer_may_use_chrome_devtools(self) -> None:
        self.assertTrue(mcp_allowed_for_role("explorer", "mcp_chrome_devtools__click"))

    def test_explorer_blocked_from_other_mcp(self) -> None:
        self.assertFalse(mcp_allowed_for_role("explorer", "mcp_filesystem__read"))

    def test_reviewer_blocked_from_chrome_devtools(self) -> None:
        self.assertFalse(mcp_allowed_for_role("reviewer", "mcp_chrome_devtools__click"))

    def test_retriever_may_use_chrome_devtools(self) -> None:
        self.assertTrue(mcp_allowed_for_role("retriever", "mcp_chrome_devtools__snapshot"))


if __name__ == "__main__":
    unittest.main()
