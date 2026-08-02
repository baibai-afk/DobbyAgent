import unittest

from agent.memory import AgentEvent, TaskMemory
from agent.session_store import get_session_detail_from_memory


class TestSessionDetail(unittest.TestCase):
    def test_merges_trailing_groups_after_interrupt(self) -> None:
        mem = TaskMemory(session_id="s1")
        mem.messages = [{"role": "user", "content": "hello"}]
        mem.events = [
            AgentEvent(type="thought", content="thinking"),
            AgentEvent(type="interrupted", content="Cancelled"),
            AgentEvent(type="status", content="Resuming"),
            AgentEvent(type="final", content="The answer is 42"),
        ]
        detail = get_session_detail_from_memory(mem)
        self.assertEqual(len(detail["turns"]), 2)
        agent_turn = detail["turns"][1]
        self.assertEqual(agent_turn["content"], "The answer is 42")

    def test_thought_fallback_when_no_final(self) -> None:
        mem = TaskMemory(session_id="s2")
        mem.messages = [{"role": "user", "content": "hi"}]
        mem.events = [
            AgentEvent(type="thought", content="Here is the reply"),
        ]
        detail = get_session_detail_from_memory(mem)
        agent_turn = detail["turns"][1]
        self.assertEqual(agent_turn["content"], "Here is the reply")


if __name__ == "__main__":
    unittest.main()
