import threading
import unittest
from unittest.mock import patch

from agent.config import reset_settings
from agent.goal.integration import accumulate_subagent_usage
from agent.goal.models import SessionGoal
from agent.memory import AgentEvent, TaskMemory
from agent.multi.runner import SubagentRunBuffer, _emit_parent_event, merge_subagent_buffers


class TestSubagentEventLock(unittest.TestCase):
    def test_concurrent_parent_events(self) -> None:
        parent = TaskMemory()

        def writer(prefix: str) -> None:
            for i in range(50):
                _emit_parent_event(
                    parent,
                    AgentEvent(type="subagent_step", content=f"{prefix}-{i}", metadata={}),
                )

        threads = [threading.Thread(target=writer, args=(f"t{idx}",)) for idx in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(len(parent.events), 200)

    def test_merge_buffers_preserves_order(self) -> None:
        parent = TaskMemory()
        buffers = [
            SubagentRunBuffer(
                role="explorer",
                task="a",
                depth=1,
                events=[AgentEvent(type="subagent_start", content="a", metadata={})],
            ),
            SubagentRunBuffer(
                role="coder",
                task="b",
                depth=1,
                events=[AgentEvent(type="subagent_start", content="b", metadata={})],
            ),
        ]
        merge_subagent_buffers(parent, buffers)
        self.assertEqual([e.content for e in parent.events], ["a", "b"])

    def test_accumulate_subagent_usage(self) -> None:
        reset_settings()
        parent = TaskMemory(session_id="p1")
        parent.session_goal = SessionGoal(session_id="p1", description="goal", token_baseline=0)
        sub = TaskMemory()
        sub.record_event(AgentEvent(type="usage", content="", metadata={"completion_tokens": 42}))
        accumulate_subagent_usage(parent, [sub])
        self.assertEqual(parent.session_goal.tokens_used, 42)


if __name__ == "__main__":
    unittest.main()
