import threading
import unittest
from unittest.mock import patch

from agent.config import reset_settings
from agent.multi.bus import AgentMessageBus


class TestMultiBus(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_post_and_list(self) -> None:
        bus = AgentMessageBus.create(session_id="sess1")
        msg = bus.post(
            run_id="run1",
            from_role="explorer",
            from_agent="a1",
            topic="research",
            content="found file x",
        )
        items = bus.list_messages(run_id="run1", topic="research")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].id, msg.id)

    def test_parent_only_hidden_from_broadcast(self) -> None:
        bus = AgentMessageBus.create()
        bus.post(
            run_id="run1",
            from_role="validator",
            from_agent="v1",
            topic="review",
            content="secret note",
            visibility="parent_only",
        )
        public = bus.list_messages(run_id="run1", include_parent_only=False)
        self.assertEqual(len(public), 0)
        parent = bus.list_messages(run_id="run1", include_parent_only=True)
        self.assertEqual(len(parent), 1)

    def test_concurrent_post(self) -> None:
        bus = AgentMessageBus.create()
        errors: list[str] = []

        def worker(index: int) -> None:
            try:
                bus.post(
                    run_id="parallel",
                    from_role="explorer",
                    from_agent=f"a{index}",
                    topic="research",
                    content=f"msg {index}",
                )
            except Exception as exc:  # noqa: BLE001 - collecting worker failures for the assertion
                errors.append(str(exc))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(bus.list_messages(run_id="parallel")), 20)


if __name__ == "__main__":
    unittest.main()
