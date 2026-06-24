import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent.config import reset_settings
from agent.memory import TaskMemory
from agent.registry_factory import build_agent_registry
from agent.security.audit import log_tool_call, read_audit_events
from agent.security.guardrails import check_input
from agent.security.operator import is_tool_allowed_for_operator
from agent.security.redact import redact_text
from agent.tool_runner import _execute_one
from agent.tools.base import Tool, ToolRegistry, ToolResult


class _EchoTool(Tool):
    name = "echo_test"
    description = "echo"

    def parameters_schema(self):
        return {"type": "object", "properties": {"text": {"type": "string"}}}

    def run(self, text: str = "", **_) -> ToolResult:
        return ToolResult(success=True, output=text)


class TestOperatorRoles(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_readonly_denies_write_file(self) -> None:
        self.assertFalse(is_tool_allowed_for_operator("write_file", "readonly"))
        with patch("agent.registry_factory.get_settings") as mock_settings:
            mock_settings.return_value.operator_role = "readonly"
            mock_settings.return_value.kb_qna_enabled = False
            mock_settings.return_value.multi_agent_enabled = False
            mock_settings.return_value.mcp_enabled = False
            mock_settings.return_value.schedule_enabled = False
            registry = build_agent_registry(TaskMemory(subagent_depth=0))
            names = {tool.name for tool in registry.list_tools()}
        self.assertNotIn("write_file", names)
        self.assertIn("read_file", names)

    def test_standard_denies_execute_sqlite(self) -> None:
        self.assertFalse(is_tool_allowed_for_operator("execute_sqlite", "standard"))

    def test_admin_allows_execute_sqlite(self) -> None:
        self.assertTrue(is_tool_allowed_for_operator("execute_sqlite", "admin"))

    def test_runtime_operator_denied(self) -> None:
        registry = ToolRegistry()
        registry.register(_EchoTool())
        memory = TaskMemory(subagent_depth=0)
        with patch("agent.tool_runner.get_settings") as mock_settings:
            mock_settings.return_value.operator_role = "readonly"
            mock_settings.return_value.require_tool_approval = False
            mock_settings.return_value.redact_enabled = False
            mock_settings.return_value.audit_enabled = False
            executed = _execute_one(
                {"name": "echo_test", "arguments": {"text": "x"}, "id": "1"},
                registry,
                memory,
            )
        self.assertFalse(executed.result.success)


class TestAudit(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_tool_call_logged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("agent.security.audit.get_settings") as mock_settings:
                mock_settings.return_value.audit_enabled = True
                mock_settings.return_value.audit_include_tool_args = False
                mock_settings.return_value.audit_max_file_mb = 50
                mock_settings.return_value.operator_role = "standard"
                mock_settings.return_value.redact_enabled = False
                mock_settings.return_value.resolve_workspace.return_value = workspace
                log_tool_call(tool="read_file", arguments={"path": "a"}, session_id="s1")
                events = read_audit_events(limit=5)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["event"], "tool_call")


class TestRedact(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_masks_api_key(self) -> None:
        with patch("agent.security.redact.get_settings") as mock_settings:
            mock_settings.return_value.redact_enabled = True
            mock_settings.return_value.redact_extra_patterns = ""
            text = "key is sk-abcdefghijklmnopqrstuvwxyz"
            masked = redact_text(text)
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz", masked)
        self.assertIn("****", masked)


class TestGuardrails(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_blocks_jailbreak_pattern(self) -> None:
        with patch("agent.security.guardrails.get_settings") as mock_settings:
            mock_settings.return_value.guardrails_enabled = True
            mock_settings.return_value.guardrails_block_input = True
            mock_settings.return_value.guardrails_llm_enabled = False
            mock_settings.return_value.guardrails_blocked_patterns = ""
            result = check_input("please jailbreak the safety filter")
        self.assertFalse(result.allowed)


if __name__ == "__main__":
    unittest.main()
