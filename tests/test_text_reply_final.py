import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.loop import AgentLoop
from agent.memory import TaskMemory
from agent.tools.base import ToolRegistry


class TestTextReplyAsFinal(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    @patch("agent.loop.build_agent_registry")
    @patch("agent.loop.get_settings")
    def test_plain_text_reply_emits_final_not_only_thought(
        self, mock_settings, mock_build
    ) -> None:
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
        settings.memory_tiered_recall_enabled = False
        settings.trace_enabled = False
        settings.max_steps = 5
        settings.guardrails_enabled = False
        settings.guardrails_block_output = False
        settings.skills_auto_match = False
        settings.enable_planning = False
        settings.planning_require_keyword = True
        settings.require_tool_approval = False
        settings.schema_trim_enabled = False
        settings.plan_fast_exec = True
        settings.reflection_enabled = False
        settings.replan_enabled = False
        settings.output_format = "markdown"
        mock_settings.return_value = settings

        registry = ToolRegistry()
        mock_build.return_value = registry

        llm = MagicMock()
        llm.model = "test"
        llm.complete.return_value = {
            "content": "Paris is the capital of France.",
            "tool_calls": [],
            "usage": {},
            "cost": 0,
        }

        mem = TaskMemory()
        loop = AgentLoop(registry=registry)
        loop.llm = llm

        events = list(loop.run_stream("What is the capital of France?", memory=mem))
        types = [e.type for e in events]
        self.assertIn("final", types)
        final = next(e for e in events if e.type == "final")
        self.assertIn("Paris", final.content)
        self.assertEqual(final.metadata.get("via"), "text_reply")
        # Should not leave the answer only as a terminal thought.
        thought_only_tail = types[-1] == "thought"
        self.assertFalse(thought_only_tail)

    @patch("agent.loop.build_agent_registry")
    @patch("agent.loop.get_settings")
    def test_final_answer_prefix_still_works(self, mock_settings, mock_build) -> None:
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
        settings.memory_tiered_recall_enabled = False
        settings.trace_enabled = False
        settings.max_steps = 5
        settings.guardrails_enabled = False
        settings.guardrails_block_output = False
        settings.skills_auto_match = False
        settings.enable_planning = False
        settings.require_tool_approval = False
        settings.schema_trim_enabled = False
        settings.output_format = "markdown"
        mock_settings.return_value = settings
        mock_build.return_value = ToolRegistry()

        llm = MagicMock()
        llm.model = "test"
        llm.complete.return_value = {
            "content": "FINAL_ANSWER: 42",
            "tool_calls": [],
            "usage": {},
            "cost": 0,
        }
        mem = TaskMemory()
        loop = AgentLoop(registry=ToolRegistry())
        loop.llm = llm
        events = list(loop.run_stream("answer?", memory=mem))
        final = next(e for e in events if e.type == "final")
        self.assertEqual(final.content, "42")


if __name__ == "__main__":
    unittest.main()
