import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.interaction import apply_approval
from agent.loop import AgentLoop
from agent.memory import PendingInteraction, TaskMemory
from agent.tools.base import Tool, ToolRegistry, ToolResult


class OkTool(Tool):
    name = "ok_tool"
    description = "ok"

    def parameters_schema(self):
        return {"type": "object", "properties": {}}

    def run(self, **_kwargs):
        return ToolResult(success=True, output="done")


class TestToolBatchResume(unittest.TestCase):
    def setUp(self):
        reset_settings()

    def test_resume_does_not_add_duplicate_assistant(self):
        registry = ToolRegistry()
        registry.register(OkTool())
        agent = AgentLoop(registry=registry, approval_callback=lambda *_: None)

        mem = TaskMemory()
        mem.add_user_message("test")
        mem.add_assistant_message(
            content="",
            tool_calls=[
                {"id": "1", "name": "ok_tool", "arguments": {}},
                {"id": "2", "name": "ok_tool", "arguments": {}},
            ],
        )
        mem.add_tool_result("1", "ok_tool", "first")
        mem.pending = PendingInteraction(
            kind="approval",
            tool_call={"id": "2", "name": "ok_tool", "arguments": {}},
            step=1,
            remaining_calls=[],
            approved=True,
        )
        mem.resume_step = 1

        with patch.object(agent, "registry", registry):
            events = list(agent._resume_pending(mem))

        assistant_tool_batches = [
            m.get("tool_calls")
            for m in mem.messages
            if m.get("role") == "assistant" and m.get("tool_calls")
        ]
        self.assertEqual(len(assistant_tool_batches), 1)
        tool_ids = [m["tool_call_id"] for m in mem.messages if m.get("role") == "tool"]
        self.assertEqual(tool_ids, ["1", "2"])
        self.assertTrue(any(event.type == "tool_result" for event in events))


if __name__ == "__main__":
    unittest.main()
