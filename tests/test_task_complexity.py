import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.memory import TaskMemory
from agent.task_complexity import (
    TaskExecutionProfile,
    apply_task_complexity,
    build_execution_profile,
    effective_bool,
    effective_max_steps,
    score_task_complexity,
)


class TestTaskComplexity(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    @patch("agent.config.get_settings")
    def test_simple_question_scores_zero(self, mock_settings) -> None:
        settings = MagicMock()
        settings.task_complexity_auto_enabled = True
        settings.planning_min_chars = 80
        settings.planning_require_keyword = True
        settings.enable_planning = True
        mock_settings.return_value = settings
        score, reasons = score_task_complexity("什么是 Python？")
        self.assertEqual(score, 0)
        self.assertEqual(reasons, ())

    @patch("agent.config.get_settings")
    def test_complex_code_task_scores_high(self, mock_settings) -> None:
        settings = MagicMock()
        settings.task_complexity_auto_enabled = True
        settings.planning_min_chars = 80
        settings.planning_require_keyword = True
        settings.enable_planning = True
        mock_settings.return_value = settings
        goal = (
            "请 refactor ChatPage 组件，然后修复滚动 bug，并运行 frontend 测试验证。"
            + ("补充说明 " * 30)
        )
        score, reasons = score_task_complexity(goal, plan_mode=True)
        self.assertGreaterEqual(score, 6)
        self.assertTrue(reasons)

    @patch("agent.config.get_settings")
    def test_build_complex_profile_enables_long_task_flags(self, mock_settings) -> None:
        settings = MagicMock()
        settings.task_complexity_auto_enabled = True
        settings.task_complexity_moderate_threshold = 3
        settings.task_complexity_complex_threshold = 6
        settings.task_complexity_max_steps_moderate = 20
        settings.task_complexity_max_steps_complex = 30
        settings.enable_planning = True
        mock_settings.return_value = settings
        profile = build_execution_profile(7, ("Plan 模式",), is_new_session=True)
        assert profile is not None
        self.assertEqual(profile.level, "complex")
        self.assertTrue(profile.force_plan)
        self.assertEqual(profile.max_steps_floor, 30)
        self.assertTrue(profile.paor_enabled)
        self.assertTrue(profile.reflection_enabled)
        self.assertTrue(profile.replan_enabled)

    @patch("agent.config.get_settings")
    def test_effective_bool_or_merge(self, mock_settings) -> None:
        settings = MagicMock()
        settings.paor_enabled = False
        mock_settings.return_value = settings
        mem = TaskMemory()
        mem.execution_profile = TaskExecutionProfile(
            score=7,
            level="complex",
            reasons=("test",),
            paor_enabled=True,
        )
        self.assertTrue(effective_bool(mem, "paor_enabled"))
        self.assertFalse(effective_bool(None, "paor_enabled"))

    @patch("agent.config.get_settings")
    def test_effective_max_steps_uses_profile_floor(self, mock_settings) -> None:
        settings = MagicMock()
        settings.task_complexity_auto_enabled = True
        settings.task_complexity_moderate_threshold = 3
        settings.task_complexity_complex_threshold = 6
        settings.task_complexity_max_steps_moderate = 20
        settings.task_complexity_max_steps_complex = 30
        settings.enable_planning = True
        mock_settings.return_value = settings
        mem = TaskMemory()
        mem.execution_profile = build_execution_profile(8, ("x",), is_new_session=True)
        self.assertEqual(effective_max_steps(mem, 15, plan_len=0), 30)
        self.assertEqual(effective_max_steps(mem, 15, plan_len=6), 30)

    @patch("agent.config.get_settings")
    def test_apply_task_complexity_emits_status(self, mock_settings) -> None:
        settings = MagicMock()
        settings.task_complexity_auto_enabled = True
        settings.planning_min_chars = 80
        settings.planning_require_keyword = True
        settings.enable_planning = True
        settings.task_complexity_moderate_threshold = 3
        settings.task_complexity_complex_threshold = 6
        settings.task_complexity_max_steps_moderate = 20
        settings.task_complexity_max_steps_complex = 30
        mock_settings.return_value = settings
        mem = TaskMemory()
        goal = "实现窗口感知功能，然后编写测试并打包安装版 " + ("x" * 80)
        event = apply_task_complexity(mem, goal, plan_mode=True, is_new_session=True)
        self.assertIsNotNone(event)
        assert event is not None
        self.assertEqual(event.metadata.get("phase"), "task_complexity")
        self.assertIsNotNone(mem.execution_profile)


if __name__ == "__main__":
    unittest.main()
