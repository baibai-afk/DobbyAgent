import unittest

from agent.memory import AgentEvent, TaskMemory
from agent.reasoning.plan import parse_plan_response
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

    def test_final_preferred_over_thought(self) -> None:
        mem = TaskMemory(session_id="s3")
        mem.messages = [{"role": "user", "content": "q"}]
        mem.events = [
            AgentEvent(type="thought", content="draft"),
            AgentEvent(type="final", content="final answer"),
        ]
        detail = get_session_detail_from_memory(mem)
        self.assertEqual(detail["turns"][1]["content"], "final answer")

    def test_fallback_when_no_groups_but_events(self) -> None:
        mem = TaskMemory(session_id="s4")
        mem.messages = [{"role": "user", "content": "hello"}]
        mem.events = [AgentEvent(type="status", content="working")]
        detail = get_session_detail_from_memory(mem)
        self.assertEqual(len(detail["turns"]), 2)
        self.assertEqual(detail["meta"]["event_count"], 1)

    def test_includes_attachments(self) -> None:
        from agent.ingest.inbox import Attachment

        mem = TaskMemory(session_id="s5")
        mem.attachments = [
            Attachment(path=".agent/inbox/s5/a.txt", kind="document", original_name="a.txt", ingested_at=1.0)
        ]
        detail = get_session_detail_from_memory(mem)
        self.assertEqual(len(detail["attachments"]), 1)
        self.assertEqual(detail["attachments"][0]["original_name"], "a.txt")

    def test_hides_goal_continuation_prompt_as_user_turn(self) -> None:
        from agent.goal.integration import CONTINUATION_PROMPT

        mem = TaskMemory(session_id="s6")
        mem.messages = [
            {"role": "user", "content": "帮我整理 README"},
            {
                "role": "user",
                "content": CONTINUATION_PROMPT.format(description="整理 README"),
            },
        ]
        mem.events = [
            AgentEvent(type="thought", content="step 1"),
            AgentEvent(type="final", content="part 1"),
            AgentEvent(type="thought", content="step 2"),
            AgentEvent(type="final", content="part 2"),
        ]
        detail = get_session_detail_from_memory(mem)
        user_turns = [t for t in detail["turns"] if t["role"] == "user"]
        self.assertEqual(len(user_turns), 1)
        self.assertEqual(user_turns[0]["content"], "帮我整理 README")
        self.assertEqual(detail["meta"]["user_turns"], 1)
        agent_turns = [t for t in detail["turns"] if t["role"] == "agent"]
        self.assertEqual(len(agent_turns), 1)
        self.assertEqual(agent_turns[0]["content"], "part 2")


if __name__ == "__main__":
    unittest.main()
