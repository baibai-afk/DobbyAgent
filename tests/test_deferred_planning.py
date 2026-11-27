import unittest
from unittest.mock import MagicMock, patch

from agent.loop import AgentLoop
from agent.memory import TaskMemory
from agent.task_complexity import effective_bool
from agent.tools.base import ToolRegistry
from agent.tools.ask_user import AskUserTool
from tests.test_loop_plan_continue import _plan_test_settings


def _disable_dag_planning(mem, key: str) -> bool:
    if key == "dag_planning_enabled":
        return False
    return effective_bool(mem, key)


class TestDeferredPlanning(unittest.TestCase):
    @patch("agent.loop.effective_bool", side_effect=_disable_dag_planning)
    @patch("agent.loop.should_plan", return_value=True)
    @patch("agent.loop.run_planning_outcome")
    @patch("agent.loop.get_settings")
    @patch("agent.loop.LLMClient")
    @patch("agent.loop.build_agent_registry")
    def test_plan_mode_emits_plan_before_ask_user(
        self,
        mock_registry,
        mock_llm_cls,
        mock_settings,
        mock_run_planning_outcome,
        _mock_should_plan,
        _mock_effective_bool,
    ):
        from agent.planner import PlanningOutcome

        _plan_test_settings(mock_settings)
        mock_run_planning_outcome.return_value = PlanningOutcome(
            subtasks=["Clarify requirements", "Implement fix"]
        )

        registry = ToolRegistry()
        registry.register(AskUserTool())
        mock_registry.return_value = registry

        llm = MagicMock()
        mock_llm_cls.return_value = llm
        llm.model = "gpt-4o-mini"
        llm.complete.return_value = {
            "content": "",
            "tool_calls": [
                {
                    "id": "1",
                    "name": "ask_user",
                    "arguments": {"question": "Which module should I change?"},
                }
            ],
            "usage": {"completion_tokens": 3},
            "cost": 0,
        }

        mem = TaskMemory()
        loop = AgentLoop(max_steps=5, ask_user_callback=lambda _q: None)

        events = list(loop.run_stream("fix the bug", memory=mem, plan_mode=True))
        self.assertFalse(mem.plan_deferred)
        self.assertEqual(mem.subtasks, ["Clarify requirements", "Implement fix"])
        self.assertIn("plan", [e.type for e in events])
        self.assertTrue(mem.pending is not None and mem.pending.kind == "ask_user")
        mock_run_planning_outcome.assert_called_once()

        mem.pending.answer = "auth module"
        resume_events = list(loop.run_stream("fix the bug", memory=mem, resume=True, plan_mode=True))

        self.assertEqual(mock_run_planning_outcome.call_count, 1)
        self.assertEqual(mem.subtasks, ["Clarify requirements", "Implement fix"])
        self.assertNotIn("plan", [e.type for e in resume_events])

    @patch("agent.loop.effective_bool", side_effect=_disable_dag_planning)
    @patch("agent.loop.should_plan", return_value=True)
    @patch("agent.loop.run_planning_outcome")
    @patch("agent.loop.get_settings")
    @patch("agent.loop.LLMClient")
    @patch("agent.loop.build_agent_registry")
    def test_auto_plan_deferred_until_ask_user_answer(
        self,
        mock_registry,
        mock_llm_cls,
        mock_settings,
        mock_run_planning_outcome,
        _mock_should_plan,
        _mock_effective_bool,
    ):
        from agent.planner import PlanningOutcome

        _plan_test_settings(mock_settings)
        mock_run_planning_outcome.return_value = PlanningOutcome(
            subtasks=["Clarify requirements", "Implement fix"]
        )

        registry = ToolRegistry()
        registry.register(AskUserTool())
        mock_registry.return_value = registry

        llm = MagicMock()
        mock_llm_cls.return_value = llm
        llm.model = "gpt-4o-mini"
        llm.complete.return_value = {
            "content": "",
            "tool_calls": [
                {
                    "id": "1",
                    "name": "ask_user",
                    "arguments": {"question": "Which module?"},
                }
            ],
            "usage": {"completion_tokens": 3},
            "cost": 0,
        }

        mem = TaskMemory()
        loop = AgentLoop(max_steps=5, ask_user_callback=lambda _q: None)

        events = list(loop.run_stream("fix the bug", memory=mem, plan_mode=False))
        self.assertTrue(mem.plan_deferred)
        self.assertEqual(mem.subtasks, [])
        self.assertEqual([e.type for e in events if e.type == "plan"], [])

        mem.pending.answer = "auth module"
        resume_events = list(loop.run_stream("fix the bug", memory=mem, resume=True))

        mock_run_planning_outcome.assert_called_once()
        self.assertEqual(mem.subtasks, ["Clarify requirements", "Implement fix"])
        self.assertIn("plan", [e.type for e in resume_events])


if __name__ == "__main__":
    unittest.main()
