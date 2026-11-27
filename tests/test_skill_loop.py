import unittest
from unittest.mock import MagicMock, patch

from agent.loop import AgentLoop
from agent.memory import AgentEvent, TaskMemory
from agent.tools.base import ToolRegistry


class TestSkillCreatedHook(unittest.TestCase):
    @patch("agent.loop.get_settings")
    @patch("agent.loop.maybe_auto_create_skill")
    def test_run_stream_emits_skill_created_after_body(self, mock_create, mock_settings):
        # Auto-create now defaults to a two-phase "propose then confirm" flow; disable
        # the confirmation step to exercise the direct persist path.
        settings = MagicMock()
        settings.skills_auto_create_confirm = False
        mock_settings.return_value = settings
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

    @patch("agent.loop.get_settings")
    @patch("agent.loop.draft_auto_skill")
    def test_proposes_before_saving_when_confirm_enabled(self, mock_draft, mock_settings):
        settings = MagicMock()
        settings.skills_auto_create_confirm = True
        mock_settings.return_value = settings
        mock_draft.return_value = MagicMock(
            name="demo", description="d", body="b", keywords=None
        )
        mem = TaskMemory()
        events = list(AgentLoop(registry=ToolRegistry())._maybe_emit_skill_created(mem))
        self.assertEqual([e.type for e in events], ["skill_proposed"])
        self.assertIsNotNone(mem.pending)
        self.assertEqual(mem.pending.kind, "skill_proposal")


if __name__ == "__main__":
    unittest.main()
