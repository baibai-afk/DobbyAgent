import unittest

from agent.goal.models import GoalState, SessionGoal
from agent.goal.parser import parse_goal_command
from agent.goal.service import GoalService, GoalTransitionError


class TestGoalParser(unittest.TestCase):
    def test_start_with_budget(self):
        cmd = parse_goal_command("/goal start 修复 CI +500k")
        assert cmd is not None
        self.assertEqual(cmd.action, "start")
        self.assertEqual(cmd.description, "修复 CI")
        self.assertEqual(cmd.extra_budget, 500_000)

    def test_resume_budget(self):
        cmd = parse_goal_command("/goal resume +2M")
        assert cmd is not None
        self.assertEqual(cmd.action, "resume")
        self.assertEqual(cmd.extra_budget, 2_000_000)

    def test_shorthand_start_without_keyword(self):
        cmd = parse_goal_command("/goal 调研并生成竞品周报")
        assert cmd is not None
        self.assertEqual(cmd.action, "start")
        self.assertEqual(cmd.description, "调研并生成竞品周报")

    def test_shorthand_start_multiline(self):
        text = "/goal 调研周报\n\n1. web_search\n2. finish_task"
        cmd = parse_goal_command(text)
        assert cmd is not None
        self.assertEqual(cmd.action, "start")
        self.assertIn("web_search", cmd.description)


class TestGoalService(unittest.TestCase):
    def setUp(self):
        self.goal = SessionGoal(session_id="s1", description="demo")
        self.service = GoalService(self.goal)

    def test_pause_and_resume(self):
        self.service.pause()
        self.assertEqual(self.goal.state, GoalState.Paused)
        self.service.resume()
        self.assertEqual(self.goal.state, GoalState.Active)

    def test_complete_is_terminal(self):
        self.service.mark_complete()
        self.assertEqual(self.goal.state, GoalState.Complete)
        with self.assertRaises(GoalTransitionError):
            self.service.resume()

    def test_paused_cannot_go_blocked_directly(self):
        self.service.pause()
        with self.assertRaises(GoalTransitionError):
            self.service._transition(GoalState.Blocked, reason="test")

    def test_budget_limit(self):
        self.goal.tokens_used = self.goal.token_budget
        self.service.apply_budget_limit()
        self.assertEqual(self.goal.state, GoalState.BudgetLimited)


if __name__ == "__main__":
    unittest.main()
