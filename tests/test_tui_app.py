import unittest
from unittest.mock import MagicMock

from textual.worker import WorkerState

from agent.cli.tui.app import AgentTuiApp


def _mock_worker(*, state: WorkerState) -> MagicMock:
    worker = MagicMock()
    worker.state = state
    worker.is_finished = state in (
        WorkerState.CANCELLED,
        WorkerState.ERROR,
        WorkerState.SUCCESS,
    )
    worker.is_running = state == WorkerState.RUNNING
    return worker


class TestTaskActive(unittest.TestCase):
    def test_idle_when_no_worker(self):
        app = AgentTuiApp.__new__(AgentTuiApp)
        app._agent_worker = None
        self.assertFalse(app._is_task_active())

    def test_memory_binding_registered(self) -> None:
        keys = {binding.key for binding in AgentTuiApp.BINDINGS}
        self.assertIn("f6", keys)
        memory_binding = next(b for b in AgentTuiApp.BINDINGS if b.key == "f6")
        self.assertEqual(memory_binding.action, "memory_menu")

    def test_active_while_running(self):
        app = AgentTuiApp.__new__(AgentTuiApp)
        app._agent_worker = _mock_worker(state=WorkerState.RUNNING)
        self.assertTrue(app._is_task_active())

    def test_idle_after_worker_success_before_cleanup(self):
        app = AgentTuiApp.__new__(AgentTuiApp)
        app._agent_worker = _mock_worker(state=WorkerState.SUCCESS)
        self.assertFalse(app._is_task_active())


if __name__ == "__main__":
    unittest.main()
