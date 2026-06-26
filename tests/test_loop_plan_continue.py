import unittest
from unittest.mock import MagicMock, patch

from agent.loop import AgentLoop, _has_pending_execution
from agent.memory import TaskMemory
from agent.reasoning.plan import PlanNode


class TestHasPendingExecution(unittest.TestCase):
    def test_subtasks_mean_pending(self):
        mem = TaskMemory()
        mem.subtasks = ["step one", "step two"]
        self.assertTrue(_has_pending_execution(mem))

    def test_done_plan_nodes_not_pending(self):
        mem = TaskMemory()
        mem.plan_nodes = [
            PlanNode(id="n1", task="a", status="done"),
            PlanNode(id="n2", task="b", status="done"),
        ]
        mem.subtasks = ["a", "b"]
        self.assertFalse(_has_pending_execution(mem))

    def test_active_plan_node_pending(self):
        mem = TaskMemory()
        mem.plan_nodes = [
            PlanNode(id="n1", task="a", status="active"),
            PlanNode(id="n2", task="b", status="pending"),
        ]
        self.assertTrue(_has_pending_execution(mem))

    def test_no_plan_not_pending(self):
        self.assertFalse(_has_pending_execution(TaskMemory()))


class TestLoopContinuesAfterPlan(unittest.TestCase):
    @patch("agent.loop.get_settings")
    @patch("agent.loop.LLMClient")
    @patch("agent.loop.build_agent_registry")
    def test_plain_text_after_plan_continues_to_next_step(
        self, mock_registry, mock_llm_cls, mock_settings
    ):
        from agent.tools.base import ToolRegistry
        from agent.tools.finish import FinishTaskTool

        settings = MagicMock()
        settings.llm_stream_enabled = False
        settings.session_checkpoint_steps = 0
        settings.paor_enabled = False
        settings.routing_enabled = False
        settings.require_tool_approval = False
        settings.rag_enabled = False
        settings.rag_auto_index = False
        settings.rag_auto_recall = False
        settings.memory_auto_recall = False
        settings.lessons_auto_recall = False
        settings.trace_enabled = False
        settings.guardrails_enabled = False
        settings.schema_trim_enabled = False
        mock_settings.return_value = settings

        registry = ToolRegistry()
        registry.register(FinishTaskTool())
        mock_registry.return_value = registry

        llm = MagicMock()
        mock_llm_cls.return_value = llm
        llm.model = "gpt-4o-mini"
        llm.complete.side_effect = [
            {
                "content": "I'll follow the plan and start working.",
                "tool_calls": [],
                "usage": {"completion_tokens": 5},
                "cost": 0,
            },
            {
                "content": "",
                "tool_calls": [
                    {
                        "id": "1",
                        "name": "finish_task",
                        "arguments": {"summary": "All steps complete."},
                    }
                ],
                "usage": {"completion_tokens": 3},
                "cost": 0,
            },
        ]

        mem = TaskMemory()
        mem.subtasks = ["Apply fix"]
        mem.messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "fix the bug"},
            {"role": "assistant", "content": "Execution plan:\n1. Apply fix"},
        ]

        events = list(AgentLoop(max_steps=5).run_stream("fix the bug", memory=mem, resume=True))

        self.assertEqual(llm.complete.call_count, 2)
        self.assertIn("final", [e.type for e in events])

    @patch("agent.loop.get_settings")
    @patch("agent.loop.LLMClient")
    @patch("agent.loop.build_agent_registry")
    def test_plain_text_without_plan_stops_after_one_step(
        self, mock_registry, mock_llm_cls, mock_settings
    ):
        settings = MagicMock()
        settings.llm_stream_enabled = False
        settings.session_checkpoint_steps = 0
        settings.paor_enabled = False
        settings.routing_enabled = False
        settings.rag_enabled = False
        settings.rag_auto_index = False
        settings.rag_auto_recall = False
        settings.memory_auto_recall = False
        settings.lessons_auto_recall = False
        settings.trace_enabled = False
        settings.guardrails_enabled = False
        settings.schema_trim_enabled = False
        mock_settings.return_value = settings

        registry = MagicMock()
        registry.openai_schemas.return_value = []
        registry.list_tools.return_value = []
        mock_registry.return_value = registry

        llm = MagicMock()
        mock_llm_cls.return_value = llm
        llm.model = "gpt-4o-mini"
        llm.complete.return_value = {
            "content": "Hello! How can I help?",
            "tool_calls": [],
            "usage": {"completion_tokens": 4},
            "cost": 0,
        }

        mem = TaskMemory()
        mem.messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hi"},
        ]

        list(AgentLoop(max_steps=5).run_stream("hi", memory=mem, resume=True))

        self.assertEqual(llm.complete.call_count, 1)

    @patch("agent.loop.get_settings")
    @patch("agent.loop.LLMClient")
    @patch("agent.loop.build_agent_registry")
    def test_text_after_tools_continues_execution(
        self, mock_registry, mock_llm_cls, mock_settings
    ):
        from agent.tools.base import ToolRegistry
        from agent.tools.finish import FinishTaskTool

        settings = MagicMock()
        settings.llm_stream_enabled = False
        settings.session_checkpoint_steps = 0
        settings.paor_enabled = False
        settings.routing_enabled = False
        settings.require_tool_approval = False
        settings.rag_enabled = False
        settings.rag_auto_index = False
        settings.rag_auto_recall = False
        settings.memory_auto_recall = False
        settings.lessons_auto_recall = False
        settings.trace_enabled = False
        settings.guardrails_enabled = False
        settings.schema_trim_enabled = False
        mock_settings.return_value = settings

        registry = ToolRegistry()
        registry.register(FinishTaskTool())
        mock_registry.return_value = registry

        llm = MagicMock()
        mock_llm_cls.return_value = llm
        llm.model = "gpt-4o-mini"
        llm.complete.side_effect = [
            {
                "content": "I've read the file; applying the fix next.",
                "tool_calls": [],
                "usage": {"completion_tokens": 8},
                "cost": 0,
            },
            {
                "content": "",
                "tool_calls": [
                    {
                        "id": "1",
                        "name": "finish_task",
                        "arguments": {"summary": "All complete"},
                    }
                ],
                "usage": {"completion_tokens": 3},
                "cost": 0,
            },
        ]

        mem = TaskMemory()
        mem.messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "fix the bug"},
        ]
        mem.events.append(
            __import__("agent.memory", fromlist=["AgentEvent"]).AgentEvent(
                type="tool_call", content="read_file", metadata={}
            )
        )

        events = list(AgentLoop(max_steps=5).run_stream("fix the bug", memory=mem, resume=True))

        self.assertEqual(llm.complete.call_count, 2)
        self.assertEqual(events[-1].type, "final")

    @patch("agent.loop.get_settings")
    @patch("agent.loop.LLMClient")
    @patch("agent.loop.build_agent_registry")
    def test_finish_task_with_remaining_subtasks_continues(
        self, mock_registry, mock_llm_cls, mock_settings
    ):
        from agent.tools.base import ToolRegistry
        from agent.tools.finish import FinishTaskTool

        settings = MagicMock()
        settings.llm_stream_enabled = False
        settings.session_checkpoint_steps = 0
        settings.paor_enabled = False
        settings.routing_enabled = False
        settings.require_tool_approval = False
        settings.rag_enabled = False
        settings.rag_auto_index = False
        settings.rag_auto_recall = False
        settings.memory_auto_recall = False
        settings.lessons_auto_recall = False
        settings.trace_enabled = False
        settings.guardrails_enabled = False
        settings.schema_trim_enabled = False
        mock_settings.return_value = settings

        registry = ToolRegistry()
        registry.register(FinishTaskTool())
        mock_registry.return_value = registry

        llm = MagicMock()
        mock_llm_cls.return_value = llm
        llm.model = "gpt-4o-mini"
        llm.complete.side_effect = [
            {
                "content": "",
                "tool_calls": [
                    {
                        "id": "1",
                        "name": "finish_task",
                        "arguments": {"summary": "Step 1 done"},
                    }
                ],
                "usage": {"completion_tokens": 3},
                "cost": 0,
            },
            {
                "content": "",
                "tool_calls": [
                    {
                        "id": "2",
                        "name": "finish_task",
                        "arguments": {"summary": "All steps complete"},
                    }
                ],
                "usage": {"completion_tokens": 3},
                "cost": 0,
            },
        ]

        mem = TaskMemory()
        mem.subtasks = ["Inspect repo", "Apply fix"]
        mem.messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "fix the bug"},
        ]

        events = list(AgentLoop(max_steps=5).run_stream("fix the bug", memory=mem, resume=True))

        self.assertEqual(llm.complete.call_count, 2)
        self.assertEqual(mem.subtasks, [])
        types = [e.type for e in events]
        self.assertIn("status", types)
        self.assertEqual(types.count("final"), 1)


if __name__ == "__main__":
    unittest.main()
