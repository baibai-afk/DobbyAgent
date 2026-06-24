import unittest
from unittest.mock import MagicMock, patch

from agent.memory import TaskMemory


class TestBrowserSessionBinding(unittest.TestCase):
    @patch("agent.browser.session.get_browser_manager")
    def test_resolve_uses_agent_session_id(self, mock_get_manager) -> None:
        from agent.browser.session import BrowserSession, resolve_session

        session = BrowserSession(
            session_id="agent-sess-1",
            page=MagicMock(),
            context=MagicMock(),
            browser=MagicMock(),
        )
        manager = MagicMock()
        manager.get_or_create.return_value = session
        mock_get_manager.return_value = manager

        mem = TaskMemory(session_id="agent-sess-1")
        resolved, sid = resolve_session(mem)

        manager.get_or_create.assert_called_once_with("agent-sess-1")
        self.assertEqual(sid, "agent-sess-1")
        self.assertEqual(mem.browser_session_id, "agent-sess-1")
        self.assertIs(resolved, session)

    def test_subagent_inherits_browser_session_id(self) -> None:
        from agent.multi.runner import run_subagent

        parent = TaskMemory(session_id="p1", browser_session_id="browser-1")
        parent.subagent_depth = 0

        with patch("agent.multi.runner.build_subagent_registry") as mock_reg:
            with patch("agent.multi.runner._emit_parent_event"):
                with patch("agent.loop.AgentLoop") as mock_loop_cls:
                    mock_loop_cls.return_value.run_subagent_stream.return_value = iter([])
                    mock_reg.return_value = MagicMock()
                    run_subagent(
                        task="check page",
                        role="explorer",
                        parent_memory=parent,
                    )
                    sub_mem = mock_loop_cls.return_value.run_subagent_stream.call_args[0][1]
                    self.assertEqual(sub_mem.browser_session_id, "browser-1")
                    self.assertEqual(sub_mem.session_id, "p1")


if __name__ == "__main__":
    unittest.main()
