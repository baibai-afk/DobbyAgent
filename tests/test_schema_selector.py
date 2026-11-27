import unittest
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.tools.base import Tool, ToolRegistry, ToolResult
from agent.tools.schema_selector import select_tool_names


class DummyTool(Tool):
  name = "dummy"
  description = "dummy tool"

  def parameters_schema(self):
    return {"type": "object", "properties": {}}

  def run(self, **kwargs):
    return ToolResult(success=True, output="ok")


class TestSchemaSelector(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def _registry(self, names: list[str]) -> ToolRegistry:
        registry = ToolRegistry()
        for name in names:
            tool = DummyTool()
            tool.name = name
            tool.description = f"tool {name}"
            registry.register(tool)
        return registry

    def test_core_tools_always_included(self) -> None:
        registry = self._registry(["read_file", "finish_task", "mcp_a__ping", "mcp_b__pong"])
        with patch("agent.tools.schema_selector.get_settings") as mock_settings:
            settings = mock_settings.return_value
            settings.schema_mcp_max_tools = 1
            settings.multi_agent_enabled = False
            settings.schedule_enabled = False
            settings.rag_enabled = False
            settings.cross_memory_enabled = False
            settings.templates_enabled = False
            settings.web_search_enabled = False
            settings.browser_enabled = False
            settings.schema_intent_match_enabled = True
            settings.schema_intent_min_score = 2.0

            names = select_tool_names(
                registry=registry,
                step=1,
                goal="hello",
                loaded_skills=[],
                recent_tool_names=[],
                subagent_depth=0,
                has_session_goal=False,
            )
            self.assertIn("read_file", names)
            self.assertIn("finish_task", names)
            self.assertEqual(len([n for n in names if n.startswith("mcp_")]), 1)

    def _code_settings(self, mock_settings: MagicMock) -> None:
        settings = mock_settings.return_value
        settings.schema_mcp_max_tools = 8
        settings.schema_intent_match_enabled = True
        settings.schema_intent_min_score = 2.0
        settings.multi_agent_enabled = False
        settings.schedule_enabled = False
        settings.rag_enabled = False
        settings.cross_memory_enabled = False
        settings.templates_enabled = False
        settings.web_search_enabled = False
        settings.browser_enabled = False
        settings.math_tools_enabled = False
        settings.sqlite_tools_enabled = False

    def test_code_keywords_add_write_tools(self) -> None:
        registry = self._registry(["read_file", "write_file", "run_command", "finish_task"])
        with patch("agent.tools.schema_selector.get_settings") as mock_settings:
            self._code_settings(mock_settings)
            names = select_tool_names(
                registry=registry,
                step=1,
                goal="fix the bug in code",
                loaded_skills=[],
                recent_tool_names=[],
                subagent_depth=0,
                has_session_goal=False,
            )
            self.assertIn("write_file", names)

    def test_chinese_fix_bug_includes_code_tools(self) -> None:
        registry = self._registry(["read_file", "write_file", "run_command", "finish_task"])
        with patch("agent.tools.schema_selector.get_settings") as mock_settings:
            self._code_settings(mock_settings)
            names = select_tool_names(
                registry=registry,
                step=1,
                goal="修这个 bug",
                loaded_skills=[],
                recent_tool_names=[],
                subagent_depth=0,
                has_session_goal=False,
            )
            self.assertIn("write_file", names)
            self.assertIn("run_command", names)

    def test_chinese_write_script_includes_code_tools(self) -> None:
        registry = self._registry(["read_file", "write_file", "run_command", "finish_task"])
        with patch("agent.tools.schema_selector.get_settings") as mock_settings:
            self._code_settings(mock_settings)
            names = select_tool_names(
                registry=registry,
                step=1,
                goal="写个脚本处理日志",
                loaded_skills=[],
                recent_tool_names=[],
                subagent_depth=0,
                has_session_goal=False,
            )
            self.assertIn("write_file", names)
            self.assertIn("run_command", names)

    def test_path_hint_includes_code_tools(self) -> None:
        registry = self._registry(["read_file", "write_file", "run_command", "finish_task"])
        with patch("agent.tools.schema_selector.get_settings") as mock_settings:
            self._code_settings(mock_settings)
            names = select_tool_names(
                registry=registry,
                step=1,
                goal="看看 src/agent/loop.py",
                loaded_skills=[],
                recent_tool_names=[],
                subagent_depth=0,
                has_session_goal=False,
            )
            self.assertIn("write_file", names)

    def test_grep_intent_includes_search_files(self) -> None:
        registry = self._registry(["read_file", "search_files", "run_command", "finish_task"])
        with patch("agent.tools.schema_selector.get_settings") as mock_settings:
            self._code_settings(mock_settings)
            settings = mock_settings.return_value
            settings.schema_intent_match_enabled = True
            settings.schema_intent_min_score = 2.0
            names = select_tool_names(
                registry=registry,
                step=1,
                goal="用 grep 搜索项目里哪里用了 SessionBusy",
                loaded_skills=[],
                recent_tool_names=[],
                subagent_depth=0,
                has_session_goal=False,
            )
            self.assertIn("search_files", names)

    def test_score_tool_intent_alias(self) -> None:
        from agent.tools.schema_selector import score_tool_intent

        score = score_tool_intent(
            "search_files",
            "Search for files matching a regex pattern",
            "grep SessionBusy across the repo",
            recent_tool_names=[],
            step=1,
        )
        self.assertGreaterEqual(score, 5.0)

    def test_openai_schemas_subset(self) -> None:
        registry = self._registry(["read_file", "write_file", "finish_task"])
        schemas = registry.openai_schemas(frozenset({"read_file", "finish_task"}))
        names = {item["function"]["name"] for item in schemas}
        self.assertEqual(names, {"read_file", "finish_task"})

    def test_prefers_subagent_delegation(self) -> None:
        from agent.tools.schema_selector import prefers_subagent_delegation

        self.assertTrue(prefers_subagent_delegation("并行调研代码结构并实现修复"))
        self.assertTrue(prefers_subagent_delegation("fix bug", has_active_plan=True))
        self.assertFalse(prefers_subagent_delegation("hi"))

    def test_needs_factual_lookup(self) -> None:
        from agent.tools.schema_selector import needs_factual_lookup

        self.assertTrue(needs_factual_lookup("三角洲行动是什么"))
        self.assertTrue(needs_factual_lookup("What is quantum computing?"))
        self.assertFalse(needs_factual_lookup("fix the bug in loop.py"))

    def test_web_tools_sticky_after_web_search(self) -> None:
        registry = self._registry(
            ["read_file", "finish_task", "web_search", "browser_navigate", "extract_page"]
        )
        with patch("agent.tools.schema_selector.get_settings") as mock_settings:
            self._code_settings(mock_settings)
            settings = mock_settings.return_value
            settings.web_search_enabled = True
            settings.browser_enabled = True
            names = select_tool_names(
                registry=registry,
                step=2,
                goal="hello",
                loaded_skills=[],
                recent_tool_names=["web_search"],
                subagent_depth=0,
                has_session_goal=False,
            )
            self.assertIn("web_search", names)
            self.assertIn("browser_navigate", names)
            self.assertIn("extract_page", names)


if __name__ == "__main__":
    unittest.main()
