import unittest
from unittest.mock import patch

from agent.config import reset_settings
from agent.multi.roles import (
    CODER_TOOLS,
    EXPLORER_TOOLS,
    PLANNER_TOOLS,
    REVIEWER_TOOLS,
    build_role_system_prompt,
    mcp_allowed_for_role,
    normalize_role,
    tools_for_role,
)


class TestMultiRoles(unittest.TestCase):
    def setUp(self):
        reset_settings()

    def test_normalize_role_invalid(self):
        self.assertEqual(normalize_role("unknown"), "general")

    def test_explorer_tools_readonly(self):
        tools = tools_for_role("explorer", depth=0, max_depth=2)
        self.assertIn("read_file", tools)
        self.assertIn("web_search", tools)
        self.assertIn("browser_navigate", tools)
        self.assertIn("browser_hover", tools)
        self.assertNotIn("write_file", tools)
        self.assertNotIn("browser_click", tools)
        self.assertNotIn("spawn_subagent", tools)

    def test_coder_has_write_tools(self):
        tools = tools_for_role("coder", depth=0, max_depth=2)
        self.assertTrue(CODER_TOOLS.issuperset(EXPLORER_TOOLS))
        self.assertIn("write_file", tools)
        self.assertIn("run_command", tools)

    def test_reviewer_readonly(self):
        tools = tools_for_role("reviewer", depth=0, max_depth=2)
        self.assertIn("read_file", tools)
        self.assertNotIn("write_file", tools)
        self.assertEqual(REVIEWER_TOOLS, tools)

    def test_planner_readonly_planning(self):
        tools = tools_for_role("planner", depth=0, max_depth=2)
        self.assertIn("read_file", tools)
        self.assertIn("finish_task", tools)
        self.assertNotIn("write_file", tools)
        self.assertEqual(tools, PLANNER_TOOLS)

    def test_retriever_has_search_when_rag(self):
        with patch("agent.multi.roles.get_settings") as mock_settings:
            mock_settings.return_value.rag_enabled = True
            mock_settings.return_value.kb_enabled = False
            mock_settings.return_value.kb_qna_enabled = False
            mock_settings.return_value.multi_agent_bus_enabled = False
            tools = tools_for_role("retriever", depth=0, max_depth=2)
        self.assertIn("semantic_search", tools)

    def test_validator_has_fact_check_when_web(self):
        with patch("agent.multi.roles.get_settings") as mock_settings:
            mock_settings.return_value.web_search_enabled = True
            mock_settings.return_value.multi_agent_bus_enabled = True
            tools = tools_for_role("validator", depth=0, max_depth=2)
        self.assertIn("fact_check", tools)
        self.assertIn("post_agent_message", tools)

    def test_creative_no_shell(self):
        with patch("agent.multi.roles.get_settings") as mock_settings:
            mock_settings.return_value.multi_agent_bus_enabled = False
            tools = tools_for_role("creative", depth=0, max_depth=2)
        self.assertIn("generate_image", tools)
        self.assertNotIn("run_command", tools)
        self.assertNotIn("edit_file", tools)

    def test_ops_has_schedule_when_enabled(self):
        with patch("agent.multi.roles.get_settings") as mock_settings:
            mock_settings.return_value.schedule_enabled = True
            mock_settings.return_value.multi_agent_bus_enabled = False
            tools = tools_for_role("ops", depth=0, max_depth=2)
        self.assertIn("create_schedule", tools)
        self.assertIn("run_command", tools)

    def test_no_update_goal_for_subagents(self):
        for role in ("explorer", "coder", "reviewer", "planner", "general", "retriever", "validator", "creative", "ops"):
            tools = tools_for_role(role, depth=0, max_depth=2)
            self.assertNotIn("update_goal", tools)

    def test_mcp_blocked_for_explorer(self):
        self.assertFalse(mcp_allowed_for_role("explorer", "mcp_fs__write"))
        self.assertTrue(mcp_allowed_for_role("explorer", "mcp_chrome_devtools__navigate"))
        self.assertTrue(mcp_allowed_for_role("coder", "mcp_fs__write"))

    def test_role_prompt_includes_task(self):
        prompt = build_role_system_prompt("explorer", "Find loop.py", "workspace src/")
        self.assertIn("explorer", prompt)
        self.assertIn("Find loop.py", prompt)
        self.assertIn("workspace src/", prompt)


if __name__ == "__main__":
    unittest.main()
