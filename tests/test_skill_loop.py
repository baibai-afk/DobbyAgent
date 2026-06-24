import unittest
from unittest.mock import MagicMock, patch

from agent.loop import AgentLoop
from agent.memory import AgentEvent, TaskMemory
from agent.tools.base import ToolRegistry


class TestSkillCreatedHook(unittest.TestCase):
    @patch("agent.loop.maybe_auto_create_skill")
    def test_run_stream_emits_skill_created_after_body(self, mock_create):
        mock_create.return_value = AgentEvent(
            type="skill_created",
            content="Saved skill 'demo'",
            metadata={"name": "demo"},
        )
        mem = TaskMemory()
        agent = AgentLoop(registry=ToolRegistry())
        events = list(agent._maybe_emit_skill_created(mem))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].type, "skill_created")
        mock_create.assert_called_once()

    @patch("agent.loop.maybe_auto_create_skill")
    def test_skips_when_pending(self, mock_create):
        mem = TaskMemory()
        mem.pending = MagicMock()
        events = list(AgentLoop(registry=ToolRegistry())._maybe_emit_skill_created(mem))
        self.assertEqual(events, [])
        mock_create.assert_not_called()


if __name__ == "__main__":
    unittest.main()
