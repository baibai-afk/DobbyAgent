import unittest
from unittest.mock import MagicMock, patch

from agent.loop import (
    AgentLoop,
    COMPLETE_PLAN_STEP_TOOL,
    _has_pending_execution,
    _make_plan_progress_event,
    _step_status_metadata,
)
from agent.memory import TaskMemory
from agent.reasoning.plan import PlanNode, build_linear_plan_execution_section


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


class TestPlanPromptAndMemory(unittest.TestCase):
    def test_linear_plan_section_highlights_current_step(self):
        text = build_linear_plan_execution_section(
            ["Inspect repo", "Apply fix"], total_steps=2
        )
        self.assertIn("Current step (1/2): Inspect repo", text)
        self.assertIn("complete_plan_step", text)

    def test_sync_plan_progress_message_updates(self):
        mem = TaskMemory()
        mem.subtasks = ["Apply fix"]
        mem.plan_total_steps = 2
        mem.sync_plan_progress_message()
        self.assertIn("Plan progress", mem.messages[-1]["content"])
        mem.subtasks = []
        mem.sync_plan_progress_message()
        self.assertIn("2/2 done", mem.messages[-1]["content"])

    def test_step_status_metadata_uses_first_subtask(self):
        mem = TaskMemory()
        mem.subtasks = ["Apply fix", "Run tests"]
        mem.plan_total_steps = 3
        meta = _step_status_metadata(mem, step=5, max_steps=15)
        self.assertEqual(meta["subtask"], "Apply fix")
        self.assertEqual(meta["subtask_index"], 2)
        self.assertEqual(meta["subtask_total"], 3)

    def test_plan_progress_event_metadata(self):
        mem = TaskMemory()
        mem.subtasks = ["Apply fix"]
        mem.plan_total_steps = 2
        event = _make_plan_progress_event(mem, step=3)
        self.assertEqual(event.type, "plan_progress")
        self.assertEqual(event.metadata["completed_index"], 1)
        self.assertEqual(event.metadata["subtask_total"], 2)


def _plan_test_settings(mock_settings):
    settings = MagicMock()
    settings.llm_stream_enabled = False
    settings.session_checkpoint_steps = 0
    settings.paor_enabled = False
    settings.plan_fast_exec = True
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
    return settings


class TestLoopContinuesAfterPlan(unittest.TestCase):
    @patch("agent.loop.get_settings")
    @patch("agent.loop.LLMClient")
    @patch("agent.loop.build_agent_registry")
    def test_plain_text_after_plan_continues_to_next_step(
        self, mock_registry, mock_llm_cls, mock_settings
    ):
        from agent.tools.base import ToolRegistry
        from agent.tools.finish import FinishTaskTool
        from agent.tools.plan_tools import CompletePlanStepTool

        _plan_test_settings(mock_settings)

        registry = ToolRegistry()
        registry.register(FinishTaskTool())
        registry.register(CompletePlanStepTool())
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
                        "name": "complete_plan_step",
                        "arguments": {"summary": "Step done"},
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
                        "arguments": {"summary": "All steps complete."},
                    }
                ],
                "usage": {"completion_tokens": 3},
                "cost": 0,
            },
        ]

        mem = TaskMemory()
        mem.subtasks = ["Apply fix"]
        mem.plan_total_steps = 1
        mem.messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "fix the bug"},
            {"role": "assistant", "content": "Execution plan:\n1. Apply fix"},
        ]

        events = list(AgentLoop(max_steps=5).run_stream("fix the bug", memory=mem, resume=True))

        self.assertEqual(llm.complete.call_count, 3)
        self.assertIn("final", [e.type for e in events])

    @patch("agent.loop.get_settings")
    @patch("agent.loop.LLMClient")
    @patch("agent.loop.build_agent_registry")
    def test_plain_text_without_plan_stops_after_one_step(
        self, mock_registry, mock_llm_cls, mock_settings
    ):
        _plan_test_settings(mock_settings)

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

        _plan_test_settings(mock_settings)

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
    def test_finish_task_with_remaining_subtasks_does_not_advance(
        self, mock_registry, mock_llm_cls, mock_settings
    ):
        from agent.tools.base import ToolRegistry
        from agent.tools.finish import FinishTaskTool

        _plan_test_settings(mock_settings)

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
        ]

        mem = TaskMemory()
        mem.subtasks = ["Inspect repo", "Apply fix"]
        mem.plan_total_steps = 2
        mem.messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "fix the bug"},
        ]

        events = []
        for event in AgentLoop(max_steps=5).run_stream("fix the bug", memory=mem, resume=True):
            events.append(event)
            if any(
                e.type == "status" and e.metadata.get("plan_continue")
                for e in events
            ):
                break

        self.assertEqual(llm.complete.call_count, 1)
        self.assertEqual(mem.subtasks, ["Inspect repo", "Apply fix"])
        types = [e.type for e in events]
        self.assertIn("status", types)
        self.assertNotIn("final", types)

    @patch("agent.loop.get_settings")
    @patch("agent.loop.LLMClient")
    @patch("agent.loop.build_agent_registry")
    def test_complete_plan_step_advances_and_emits_progress(
        self, mock_registry, mock_llm_cls, mock_settings
    ):
        from agent.tools.base import ToolRegistry
        from agent.tools.finish import FinishTaskTool
        from agent.tools.plan_tools import CompletePlanStepTool

        _plan_test_settings(mock_settings)

        registry = ToolRegistry()
        registry.register(FinishTaskTool())
        registry.register(CompletePlanStepTool())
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
                        "name": COMPLETE_PLAN_STEP_TOOL,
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
                        "name": COMPLETE_PLAN_STEP_TOOL,
                        "arguments": {"summary": "Step 2 done"},
                    }
                ],
                "usage": {"completion_tokens": 3},
                "cost": 0,
            },
            {
                "content": "",
                "tool_calls": [
                    {
                        "id": "3",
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
        mem.plan_total_steps = 2
        mem.messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "fix the bug"},
        ]

        events = list(AgentLoop(max_steps=5).run_stream("fix the bug", memory=mem, resume=True))

        self.assertEqual(mem.subtasks, [])
        types = [e.type for e in events]
        self.assertIn("plan_progress", types)
        self.assertIn("status", types)
        self.assertEqual(types.count("final"), 1)


if __name__ == "__main__":
    unittest.main()
