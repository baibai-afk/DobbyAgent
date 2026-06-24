import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.goal.daily_usage import add_daily_tokens, get_daily_usage, is_daily_limit_exceeded, reset_daily_usage_override
from agent.goal.integration import evaluate_continuation
from agent.goal.models import GoalState, SessionGoal
from agent.goal.service import GoalService
from agent.memory import AgentEvent, TaskMemory


class TestDailyUsage(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_accumulate_and_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.goal.daily_usage.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_settings.return_value.schedule_timezone = "UTC"
                mock_settings.return_value.daily_token_limit = 1000

                add_daily_tokens(400)
                add_daily_tokens(500)
                usage = get_daily_usage()
                self.assertEqual(usage["tokens_used"], 900)
                self.assertFalse(is_daily_limit_exceeded())

                add_daily_tokens(200)
                self.assertTrue(is_daily_limit_exceeded())

                reset_daily_usage_override()
                self.assertFalse(is_daily_limit_exceeded())

    def test_usage_limited_continuation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.goal.daily_usage.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = workspace
                mock_settings.return_value.schedule_timezone = "UTC"
                mock_settings.return_value.daily_token_limit = 100
                add_daily_tokens(150)

                mem = TaskMemory(session_id="s1")
                mem.session_goal = SessionGoal(session_id="s1", description="test")
                mem.record_event(
                    AgentEvent(type="usage", content="", metadata={"completion_tokens": 10})
                )

                from agent.goal.integration import GoalContinuation

                decision = evaluate_continuation(
                    mem,
                    had_tool_calls=False,
                    finish_called=True,
                    premature_stop=True,
                )
                self.assertEqual(decision, GoalContinuation.UsageLimited)
                assert mem.session_goal is not None
                self.assertEqual(mem.session_goal.state, GoalState.UsageLimited)


if __name__ == "__main__":
    unittest.main()
