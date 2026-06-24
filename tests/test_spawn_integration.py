import unittest

from agent.config import reset_settings
from agent.memory import TaskMemory
from agent.registry_factory import build_agent_registry, build_subagent_registry


class TestSpawnIntegration(unittest.TestCase):
    def setUp(self):
        reset_settings()

    def test_parent_registry_has_spawn_tools(self):
        registry = build_agent_registry(TaskMemory(subagent_depth=0))
        names = {tool.name for tool in registry.list_tools()}
        self.assertIn("spawn_subagent", names)
        self.assertIn("spawn_subagents", names)

    def test_subagent_registry_has_no_spawn(self):
        registry = build_subagent_registry("explorer", depth=0)
        names = {tool.name for tool in registry.list_tools()}
        self.assertNotIn("spawn_subagent", names)
        self.assertNotIn("spawn_subagents", names)
        self.assertNotIn("update_goal", names)
        self.assertIn("read_file", names)

    def test_coder_subagent_has_write_tools(self):
        registry = build_subagent_registry("coder", depth=0)
        names = {tool.name for tool in registry.list_tools()}
        self.assertIn("write_file", names)
        self.assertIn("run_command", names)

    def test_deep_parent_registry_excludes_spawn(self):
        registry = build_agent_registry(TaskMemory(subagent_depth=1))
        names = {tool.name for tool in registry.list_tools()}
        self.assertNotIn("spawn_subagent", names)


if __name__ == "__main__":
    unittest.main()
