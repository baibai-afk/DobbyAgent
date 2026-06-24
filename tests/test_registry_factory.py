import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.memory import TaskMemory
from agent.registry_factory import build_agent_registry


class TestRegistryMcpErrors(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    @patch("agent.registry_factory.get_mcp_manager")
    def test_mcp_failure_surfaces_errors(self, mock_get_manager) -> None:
        manager = MagicMock()
        manager.server_statuses.return_value = []
        manager.list_all_tools.side_effect = RuntimeError("connection refused")
        mock_get_manager.return_value = manager

        mem = TaskMemory()
        build_agent_registry(mem)

        self.assertEqual(len(mem.mcp_errors), 1)
        self.assertIn("connection refused", mem.mcp_errors[0])


if __name__ == "__main__":
    unittest.main()
