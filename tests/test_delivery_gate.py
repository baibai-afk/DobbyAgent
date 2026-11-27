import unittest
from typing import Any
from unittest.mock import patch

from agent.config import reset_settings
from agent.delivery import (
    build_gate_nudge,
    build_unverified_caveat,
    changed_path,
    is_verification_call,
)
from agent.memory import TaskMemory
from agent.tools.base import Tool, ToolRegistry, ToolResult


class TestVerificationDetection(unittest.TestCase):
    def test_verify_project_always_counts(self) -> None:
        self.assertTrue(is_verification_call("verify_project", {}))

    def test_test_commands_count(self) -> None:
        for command in (
            "python -m pytest tests/ -q",
            "npm test",
            "pnpm run test",
            "yarn test",
            "cargo test",
            "go test ./...",
            "ruff check .",
            "tsc --noEmit",
            "npx vitest run",
        ):
            self.assertTrue(
                is_verification_call("run_command", {"command": command}), command
            )

    def test_ordinary_commands_do_not_count(self) -> None:
        for command in ("ls -la", "git status", "echo hi", "python script.py"):
            self.assertFalse(
                is_verification_call("run_command", {"command": command}), command
            )

    def test_changed_path_only_for_mutations(self) -> None:
        self.assertEqual(changed_path("edit_file", {"path": "a.py"}), "a.py")
        self.assertEqual(changed_path("write_file", {"path": "b.py"}), "b.py")
        self.assertIsNone(changed_path("read_file", {"path": "a.py"}))


class TestMemoryEvidence(unittest.TestCase):
    def test_unverified_then_verified(self) -> None:
        mem = TaskMemory()
        self.assertFalse(mem.has_unverified_changes())
        mem.mark_file_changed(r".\src\app.py")
        self.assertTrue(mem.has_unverified_changes())
        self.assertIn("src/app.py", mem.files_changed)
        mem.record_verification(passed=True, detail="pytest")
        self.assertFalse(mem.has_unverified_changes())
        self.assertTrue(mem.verification_passed)

    def test_failed_verification_still_unverified(self) -> None:
        mem = TaskMemory()
        mem.mark_file_changed("src/app.py")
        mem.record_verification(passed=False, detail="pytest")
        self.assertTrue(mem.verification_attempted)
        self.assertTrue(mem.has_unverified_changes())


class TestGateMessages(unittest.TestCase):
    def test_nudge_mentions_files_and_verify(self) -> None:
        text = build_gate_nudge(["a.py", "b.py"], auto_verified=False, verify_failed=False)
        self.assertIn("a.py", text)
        self.assertIn("verify", text.lower())

    def test_failed_verify_nudge(self) -> None:
        text = build_gate_nudge(["a.py"], auto_verified=True, verify_failed=True)
        self.assertIn("failures", text.lower())

    def test_caveat_lists_files(self) -> None:
        text = build_unverified_caveat(["a.py", "b.py"], "pytest")
        self.assertIn("a.py", text)
        self.assertIn("未验证", text)


class _StubVerifyTool(Tool):
    name = "verify_project"
    description = "stub"

    def __init__(self, *, success: bool = True, output: str = "ok") -> None:
        self.success = success
        self.output = output
        self.calls = 0

    def parameters_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}}

    def run(self, **_: Any) -> ToolResult:
        self.calls += 1
        return ToolResult(success=self.success, output=self.output)


def _drain(gen):
    events = []
    try:
        while True:
            events.append(next(gen))
    except StopIteration as stop:
        return events, stop.value


class TestDeliveryGate(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def _loop(self, registry: ToolRegistry | None = None, *, subagent: bool = False):
        from agent.loop import AgentLoop

        with patch("agent.loop.LLMClient"):
            return AgentLoop(registry=registry or ToolRegistry(), subagent_mode=subagent)

    def test_noop_without_changes(self) -> None:
        loop = self._loop()
        mem = TaskMemory()
        events, blocked = _drain(loop._delivery_gate(mem, 1))
        self.assertFalse(blocked)
        self.assertEqual(events, [])

    def test_disabled_by_setting(self) -> None:
        loop = self._loop()
        mem = TaskMemory()
        mem.mark_file_changed("a.py")
        with patch("agent.loop.get_settings") as mock_settings:
            mock_settings.return_value.delivery_gate_enabled = False
            events, blocked = _drain(loop._delivery_gate(mem, 1))
        self.assertFalse(blocked)
        self.assertEqual(events, [])

    def test_subagent_mode_never_blocks(self) -> None:
        loop = self._loop(subagent=True)
        mem = TaskMemory()
        mem.mark_file_changed("a.py")
        _events, blocked = _drain(loop._delivery_gate(mem, 1))
        self.assertFalse(blocked)

    def test_blocks_and_nudges_when_no_verify_tool(self) -> None:
        loop = self._loop()
        mem = TaskMemory()
        mem.mark_file_changed("src/app.py")
        events, blocked = _drain(loop._delivery_gate(mem, 3))
        self.assertTrue(blocked)
        self.assertTrue(any(e.type == "status" and e.metadata.get("phase") == "delivery_gate" for e in events))
        # A nudge was injected as a user turn so the model sees it next step.
        self.assertEqual(mem.messages[-1]["role"], "user")
        self.assertIn("src/app.py", mem.messages[-1]["content"])

    def test_auto_verify_passes_and_allows_finish(self) -> None:
        tool = _StubVerifyTool(success=True)
        registry = ToolRegistry()
        registry.register(tool)
        loop = self._loop(registry)
        mem = TaskMemory()
        mem.mark_file_changed("src/app.py")
        with patch("agent.loop.get_settings") as mock_settings, patch(
            "agent.approval.requires_approval", return_value=False
        ), patch("agent.tools.verify_project.detect_verify_command", return_value="python -m pytest"):
            mock_settings.return_value.delivery_gate_enabled = True
            mock_settings.return_value.delivery_gate_reviewer_enabled = False
            mock_settings.return_value.require_tool_approval = False
            mock_settings.return_value.resolve_workspace.return_value = None
            events, blocked = _drain(loop._delivery_gate(mem, 2))
        self.assertFalse(blocked)
        self.assertEqual(tool.calls, 1)
        self.assertTrue(mem.verification_passed)
        self.assertTrue(any(e.type == "tool_call" and e.content == "verify_project" for e in events))

    def test_auto_verify_failure_blocks(self) -> None:
        tool = _StubVerifyTool(success=False, output="2 failed")
        registry = ToolRegistry()
        registry.register(tool)
        loop = self._loop(registry)
        mem = TaskMemory()
        mem.mark_file_changed("src/app.py")
        with patch("agent.loop.get_settings") as mock_settings, patch(
            "agent.approval.requires_approval", return_value=False
        ), patch("agent.tools.verify_project.detect_verify_command", return_value="python -m pytest"):
            mock_settings.return_value.delivery_gate_enabled = True
            mock_settings.return_value.require_tool_approval = False
            mock_settings.return_value.resolve_workspace.return_value = None
            _events, blocked = _drain(loop._delivery_gate(mem, 2))
        self.assertTrue(blocked)
        self.assertFalse(mem.verification_passed)
        self.assertIn("failures", mem.messages[-1]["content"].lower())

    def test_budget_exhausted_allows_finish(self) -> None:
        from agent.loop import DELIVERY_GATE_MAX_BLOCKS

        loop = self._loop()
        mem = TaskMemory()
        mem.mark_file_changed("a.py")
        mem.delivery_gate_blocks = DELIVERY_GATE_MAX_BLOCKS
        _events, blocked = _drain(loop._delivery_gate(mem, 1))
        self.assertFalse(blocked)


class TestFinalCaveat(unittest.TestCase):
    def test_finalize_adds_caveat_for_unverified_changes(self) -> None:
        from agent.loop import _finalize_finish_task

        mem = TaskMemory()
        mem.mark_file_changed("src/app.py")
        event = _finalize_finish_task(mem, 1, "All done.", subagent_mode=False)
        self.assertIn("未验证", event.content)
        self.assertIn("src/app.py", event.content)

    def test_finalize_clean_when_verified(self) -> None:
        from agent.loop import _finalize_finish_task

        mem = TaskMemory()
        mem.mark_file_changed("src/app.py")
        mem.record_verification(passed=True, detail="pytest")
        event = _finalize_finish_task(mem, 1, "All done.", subagent_mode=False)
        self.assertNotIn("未验证", event.content)


if __name__ == "__main__":
    unittest.main()
