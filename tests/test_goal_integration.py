import unittest
from unittest.mock import MagicMock, patch

from agent.goal.integration import GoalContinuation, evaluate_continuation
from agent.goal.models import GoalState, SessionGoal
from agent.memory import AgentEvent, TaskMemory


class TestGoalIntegration(unittest.TestCase):
    def _memory_with_goal(self, **goal_kwargs) -> TaskMemory:
        mem = TaskMemory(session_id="s1")
        goal = SessionGoal(session_id="s1", description="fix ci", **goal_kwargs)
        mem.session_goal = goal
        return mem

    def test_auto_resume_on_premature_stop(self):
        mem = self._memory_with_goal()
        decision = evaluate_continuation(
            mem,
            had_tool_calls=False,
            finish_called=False,
            premature_stop=True,
        )
        self.assertEqual(decision, GoalContinuation.AutoResume)

    def test_stop_without_goal(self):
        mem = TaskMemory()
        decision = evaluate_continuation(
            mem,
            had_tool_calls=False,
            finish_called=False,
            premature_stop=True,
        )
        self.assertEqual(decision, GoalContinuation.Stop)

    def test_budget_limited(self):
        mem = self._memory_with_goal(token_budget=100)
        mem.events.append(
            AgentEvent(
                type="usage",
                content="",
                metadata={
                    "prompt_tokens": 1000,
                    "completion_tokens": 150,
                    "total_tokens": 1150,
                },
            )
        )
        decision = evaluate_continuation(
            mem,
            had_tool_calls=False,
            finish_called=False,
            premature_stop=True,
        )
        self.assertEqual(decision, GoalContinuation.BudgetLimited)
        assert mem.session_goal is not None
        self.assertEqual(mem.session_goal.state, GoalState.BudgetLimited)

    def test_session_total_tokens_sums_completion_only(self):
        from agent.goal.integration import session_total_tokens

        mem = TaskMemory()
        mem.events = [
            AgentEvent(
                type="usage",
                content="",
                metadata={"prompt_tokens": 500, "completion_tokens": 10},
            ),
            AgentEvent(
                type="usage",
                content="",
                metadata={"prompt_tokens": 800, "completion_tokens": 25},
            ),
        ]
        self.assertEqual(session_total_tokens(mem), 35)

    def test_goal_baseline_subtracts_completion_tokens(self):
        from agent.goal.integration import session_total_tokens
        from agent.goal.service import GoalService

        mem = TaskMemory(session_id="s1")
        mem.events.append(
            AgentEvent(
                type="usage",
                content="",
                metadata={"prompt_tokens": 100, "completion_tokens": 40},
            )
        )
        baseline = session_total_tokens(mem)
        goal = GoalService(None).start(
            "s1", "task", token_baseline=baseline, token_budget=200
        )
        mem.session_goal = goal
        mem.events.append(
            AgentEvent(
                type="usage",
                content="",
                metadata={"prompt_tokens": 200, "completion_tokens": 30},
            )
        )
        GoalService(goal).update_tokens_used(session_total_tokens(mem))
        self.assertEqual(goal.tokens_used, 30)

    def test_complete_requested(self):
        mem = self._memory_with_goal(complete_requested=True)
        decision = evaluate_continuation(
            mem,
            had_tool_calls=True,
            finish_called=True,
            premature_stop=True,
        )
        self.assertEqual(decision, GoalContinuation.Complete)

    def test_step_limit_triggers_auto_resume(self):
        mem = self._memory_with_goal()
        decision = evaluate_continuation(
            mem,
            had_tool_calls=True,
            finish_called=False,
            premature_stop=True,
            step_limit_reached=True,
        )
        self.assertEqual(decision, GoalContinuation.AutoResume)

    def test_finish_called_stops_auto_resume(self):
        mem = self._memory_with_goal()
        decision = evaluate_continuation(
            mem,
            had_tool_calls=True,
            finish_called=True,
            premature_stop=True,
        )
        self.assertEqual(decision, GoalContinuation.Stop)


class TestGoalLoopResume(unittest.TestCase):
    @patch("agent.loop.get_settings")
    @patch("agent.loop.LLMClient")
    @patch("agent.loop.build_agent_registry")
    def test_implicit_stop_triggers_goal_resume_event(
        self, mock_registry, mock_llm_cls, mock_settings
    ):
        from agent.loop import AgentLoop

        settings = MagicMock()
        settings.llm_stream_enabled = False
        settings.session_checkpoint_steps = 0
        settings.paor_enabled = True
        settings.routing_enabled = False
        settings.memory_auto_recall = False
        settings.rag_auto_recall = False
        settings.lessons_auto_recall = False
        settings.rag_enabled = False
        settings.rag_auto_index = False
        mock_settings.return_value = settings

        registry = MagicMock()
        registry.openai_schemas.return_value = []
        registry.list_tools.return_value = []
        mock_registry.return_value = registry

        llm = MagicMock()
        mock_llm_cls.return_value = llm
        llm.model = "gpt-4o-mini"
        llm.complete.side_effect = [
            {"content": "partial work done", "tool_calls": [], "usage": {}, "cost": 0},
            {"content": "still not done", "tool_calls": [], "usage": {}, "cost": 0},
        ]

        mem = TaskMemory(session_id="s1")
        mem.session_goal = SessionGoal(session_id="s1", description="fix ci", max_auto_resumes=1)
        mem.messages = [{"role": "system", "content": "sys"}, {"role": "user", "content": "go"}]

        agent = AgentLoop(max_steps=15)
        events = list(agent.run_stream("go", memory=mem, resume=True))

        types = [e.type for e in events]
        self.assertIn("goal_resume", types)

    @patch("agent.loop.get_settings")
    @patch("agent.loop.LLMClient")
    @patch("agent.loop.build_agent_registry")
    def test_step_limit_triggers_goal_resume_event(
        self, mock_registry, mock_llm_cls, mock_settings
    ):
        from agent.loop import AgentLoop

        settings = MagicMock()
        settings.llm_stream_enabled = False
        settings.session_checkpoint_steps = 0
        settings.paor_enabled = True
        settings.routing_enabled = False
        settings.rag_enabled = False
        settings.rag_auto_index = False
        settings.memory_auto_recall = False
        settings.rag_auto_recall = False
        settings.lessons_auto_recall = False
        mock_settings.return_value = settings

        registry = MagicMock()
        registry.openai_schemas.return_value = []
        registry.list_tools.return_value = []
        mock_registry.return_value = registry

        llm = MagicMock()
        mock_llm_cls.return_value = llm
        llm.model = "gpt-4o-mini"
        llm.complete.side_effect = [
            {
                "content": "working",
                "tool_calls": [{"id": "1", "name": "read_file", "arguments": {"path": "a.txt"}}],
                "usage": {},
                "cost": 0,
            },
            {
                "content": "still working",
                "tool_calls": [],
                "usage": {},
                "cost": 0,
            },
        ]

        mem = TaskMemory(session_id="s1")
        mem.session_goal = SessionGoal(session_id="s1", description="fix ci", max_auto_resumes=2)
        mem.messages = [{"role": "system", "content": "sys"}, {"role": "user", "content": "go"}]

        registry.execute.return_value = __import__(
            "agent.tools.base", fromlist=["ToolResult"]
        ).ToolResult(success=True, output="ok")

        agent = AgentLoop(max_steps=1)
        events = list(agent.run_stream("go", memory=mem, resume=True))

        types = [e.type for e in events]
        self.assertIn("step_limit", types)
        self.assertNotIn("goal_resume", types)
        self.assertIsNotNone(mem.pending)
        assert mem.pending is not None
        self.assertEqual(mem.pending.kind, "step_limit")

    @patch("agent.loop.get_settings")
    @patch("agent.loop.LLMClient")
    @patch("agent.loop.build_agent_registry")
    def test_finish_task_completes_active_goal_without_resume(
        self, mock_registry, mock_llm_cls, mock_settings
    ):
        from agent.goal.models import GoalState
        from agent.loop import AgentLoop
        from agent.tools.base import ToolRegistry
        from agent.tools.finish import FinishTaskTool

        settings = MagicMock()
        settings.llm_stream_enabled = False
        settings.session_checkpoint_steps = 0
        settings.paor_enabled = True
        settings.routing_enabled = False
        settings.memory_auto_recall = False
        settings.rag_auto_recall = False
        settings.lessons_auto_recall = False
        settings.rag_enabled = False
        settings.rag_auto_index = False
        mock_settings.return_value = settings

        registry = ToolRegistry()
        registry.register(FinishTaskTool())
        mock_registry.return_value = registry

        llm = MagicMock()
        mock_llm_cls.return_value = llm
        llm.model = "gpt-4o-mini"
        llm.complete.return_value = {
            "content": "",
            "tool_calls": [
                {
                    "id": "1",
                    "name": "finish_task",
                    "arguments": {"summary": "All done."},
                }
            ],
            "usage": {"completion_tokens": 3},
            "cost": 0,
        }

        mem = TaskMemory(session_id="s1")
        mem.session_goal = SessionGoal(session_id="s1", description="fix ci", max_auto_resumes=3)
        mem.messages = [{"role": "system", "content": "sys"}, {"role": "user", "content": "go"}]

        events = list(AgentLoop(max_steps=5).run_stream("go", memory=mem, resume=True))

        types = [e.type for e in events]
        self.assertEqual(types.count("final"), 1)
        self.assertNotIn("goal_resume", types)
        self.assertEqual(llm.complete.call_count, 1)
        assert mem.session_goal is not None
        self.assertEqual(mem.session_goal.state, GoalState.Complete)
        self.assertTrue(mem.session_goal.complete_requested)


if __name__ == "__main__":
    unittest.main()
