import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.planner import clear_plan_cache, run_planning, should_plan


class TestShouldPlan(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_long_simple_goal_does_not_plan(self) -> None:
        goal = "a" * 100
        self.assertFalse(should_plan(goal))

    def test_long_goal_with_keyword_plans(self) -> None:
        goal = "读取 data.csv 然后 生成报告 " + ("x" * 80)
        self.assertTrue(should_plan(goal))

    @patch("agent.planner.get_settings")
    def test_english_multi_step_goal_plans(self, mock_settings) -> None:
        settings = MagicMock()
        settings.enable_planning = True
        settings.planning_min_chars = 40
        settings.planning_require_keyword = True
        mock_settings.return_value = settings
        goal = "Fix CI and then run all tests across the repo " + ("x" * 20)
        self.assertTrue(should_plan(goal))

    @patch("agent.planner.get_settings")
    def test_english_numbered_list_plans(self, mock_settings) -> None:
        settings = MagicMock()
        settings.enable_planning = True
        settings.planning_min_chars = 40
        settings.planning_require_keyword = True
        mock_settings.return_value = settings
        goal = "1. Read logs\n2. Fix errors\n3. Deploy fix " + ("x" * 10)
        self.assertTrue(should_plan(goal))

    def test_short_compound_without_length_does_not_plan(self) -> None:
        self.assertFalse(should_plan("统计销售数据并生成图表"))

    def test_plan_cache_avoids_repeat_llm(self) -> None:
        clear_plan_cache()
        llm = MagicMock()
        llm.complete.return_value = {
            "content": '{"subtasks": ["step one", "step two"]}',
        }
        goal = "首先读取数据然后生成报告 " + ("x" * 80)
        first = run_planning(goal, llm)
        second = run_planning(goal, llm)
        self.assertEqual(first, ["step one", "step two"])
        self.assertEqual(second, first)
        llm.complete.assert_called_once()
        clear_plan_cache()


if __name__ == "__main__":
    unittest.main()
