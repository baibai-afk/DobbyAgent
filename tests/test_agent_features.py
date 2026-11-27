import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from agent.config import reset_settings
from agent.context import compress_messages, repair_tool_call_messages
from agent.memory import AgentEvent, TaskMemory
from agent.planner import should_plan, _parse_subtasks
from agent.session_store import create_session, get_session_detail, init_db, load_session, save_session
from agent.tool_runner import execute_tool_calls, tool_fingerprint
from agent.tools.base import Tool, ToolRegistry, ToolResult
from agent.tools.finish import FinishTaskTool


class DummyTool(Tool):
    name = "dummy"
    description = "dummy"

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    def parameters_schema(self):
        return {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"]}

    def run(self, x: str, **_):
        self.calls += 1
        if self.fail:
            return ToolResult(success=False, output="fail")
        return ToolResult(success=True, output=f"ok:{x}")


class TestFinishTool(unittest.TestCase):
    def test_finish_task_returns_summary(self):
        tool = FinishTaskTool()
        result = tool.run(summary="done")
        self.assertTrue(result.success)
        self.assertEqual(result.output, "done")


class TestDuplicateGuard(unittest.TestCase):
    def test_block_after_two_failures(self):
        memory = TaskMemory()
        registry = ToolRegistry()
        tool = DummyTool(fail=True)
        registry.register(tool)
        call = {"id": "1", "name": "dummy", "arguments": {"x": "a"}}

        execute_tool_calls([call], registry, memory)
        execute_tool_calls([call], registry, memory)
        results = execute_tool_calls([call], registry, memory)

        self.assertTrue(results[0].blocked)
        self.assertIn("Blocked", results[0].result.output)


class TestParallelTools(unittest.TestCase):
    def test_readonly_calls_complete(self):
        from agent.tools.file import ListDirectoryTool

        memory = TaskMemory()
        registry = ToolRegistry()
        registry.register(ListDirectoryTool())

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.txt").write_text("A", encoding="utf-8")

            with patch("agent.tools.file.get_settings") as mock_settings:
                mock_settings.return_value.resolve_workspace.return_value = root.resolve()
                calls = [
                    {"id": "1", "name": "list_directory", "arguments": {"path": "."}},
                    {"id": "2", "name": "list_directory", "arguments": {"path": "."}},
                ]
                results = execute_tool_calls(calls, registry, memory)
                self.assertEqual(len(results), 2)
                self.assertTrue(all(r.result.success for r in results), results)


class TestContextCompress(unittest.TestCase):
    def test_sanitize_tool_content(self):
        from agent.context import sanitize_messages_for_llm

        messages = [
            {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function", "function": {"name": "x", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "1", "name": "x", "content": None},
        ]
        sanitized = sanitize_messages_for_llm(messages)
        self.assertEqual(sanitized[-1]["content"], "")

    def test_repair_missing_tool_results(self):
        messages = [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": "{}"},
                    },
                    {
                        "id": "2",
                        "type": "function",
                        "function": {"name": "list_directory", "arguments": "{}"},
                    },
                ],
            },
            {"role": "tool", "tool_call_id": "1", "name": "read_file", "content": "ok"},
        ]
        repaired = repair_tool_call_messages(messages)
        tool_ids = [m["tool_call_id"] for m in repaired if m.get("role") == "tool"]
        self.assertEqual(tool_ids, ["1", "2"])

    def test_repair_keeps_parallel_tool_results(self):
        """A single assistant turn may legitimately emit 2+ tool calls in a row."""
        from agent.context import repair_tool_call_messages

        messages = [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"id": "1", "type": "function", "function": {"name": "a", "arguments": "{}"}},
                    {"id": "2", "type": "function", "function": {"name": "b", "arguments": "{}"}},
                ],
            },
            {"role": "tool", "tool_call_id": "1", "name": "a", "content": "ok1"},
            {"role": "tool", "tool_call_id": "2", "name": "b", "content": "ok2"},
        ]
        repaired = repair_tool_call_messages(messages)
        self.assertEqual(
            [m.get("tool_call_id") for m in repaired if m.get("role") == "tool"],
            ["1", "2"],
        )
        # The tool_calls block must survive intact (it used to collapse into plain text).
        self.assertTrue(repaired[0].get("tool_calls"))
        self.assertNotIn("Removed invalid tool-call block", str(repaired[0].get("content")))

    @patch("agent.context.get_settings")
    def test_truncates_old_tool_results(self, mock_settings):
        settings = MagicMock()
        settings.memory_keep_turns = 4
        settings.tool_result_max_chars = 400
        settings.tool_result_summarize_threshold = 400
        settings.memory_compress_after_steps = 10
        settings.incremental_compress_enabled = False
        mock_settings.return_value = settings
        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "u1"},
            {"role": "assistant", "content": "a1"},
            {"role": "tool", "name": "read_file", "content": "x" * 1000},
            {"role": "user", "content": "u2"},
            {"role": "assistant", "content": "a2"},
            {"role": "tool", "name": "read_file", "content": "y" * 1000},
            {"role": "user", "content": "u3"},
            {"role": "assistant", "content": "a3"},
            {"role": "tool", "name": "read_file", "content": "z" * 1000},
            {"role": "user", "content": "u4"},
            {"role": "assistant", "content": "a4"},
            {"role": "tool", "name": "read_file", "content": "w" * 1000},
            {"role": "user", "content": "u5"},
        ]
        compressed = compress_messages(messages, step=1)
        old_tools = [m for m in compressed if m.get("role") == "tool"]
        self.assertTrue(old_tools)
        # Old turns are compressed by summarize_tool_output (head/tail + marker).
        self.assertTrue(
            any("[summarized tool output" in m["content"] for m in old_tools[:-1])
        )


class TestSessionStore(unittest.TestCase):
    def setUp(self):
        reset_settings()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name)
        patcher = patch("agent.session_store.get_settings")
        self.mock_settings = patcher.start()
        self.addCleanup(patcher.stop)
        settings = MagicMock()
        settings.resolve_workspace.return_value = self.workspace
        self.mock_settings.return_value = settings
        init_db()

    def test_loaded_skills_roundtrip(self):
        session_id = create_session("skills-test")
        memory = TaskMemory(session_id=session_id, title="skills-test")
        memory.loaded_skills = ["demo", "deploy"]
        # Sessions without conversation content are intentionally dropped.
        memory.add_user_message("hello")
        save_session(memory)
        loaded = load_session(session_id)
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded.loaded_skills, ["demo", "deploy"])

    def test_infer_final_answer_falls_back_to_thought(self) -> None:
        mem = TaskMemory()
        mem.record_event(AgentEvent(type="thought", content="Research complete: 3 files found"))
        self.assertEqual(mem.infer_final_answer(), "Research complete: 3 files found")

    def test_session_goal_roundtrip(self):
        from agent.goal.models import SessionGoal

        session_id = create_session("goal-test")
        memory = TaskMemory(session_id=session_id, title="goal-test")
        memory.session_goal = SessionGoal(session_id=session_id, description="fix ci", token_budget=200_000)
        memory.add_user_message("fix ci")
        save_session(memory)
        loaded = load_session(session_id)
        assert loaded is not None
        assert loaded.session_goal is not None
        self.assertEqual(loaded.session_goal.description, "fix ci")
        self.assertEqual(loaded.session_goal.token_budget, 200_000)

    def test_roundtrip(self):
        session_id = create_session("test")
        memory = TaskMemory(session_id=session_id, title="test")
        memory.add_user_message("hello")
        memory.record_event(AgentEvent(type="final", content="done", metadata={}))
        memory.messages.append({"role": "assistant", "content": "done"})
        save_session(memory)

        loaded = load_session(session_id)
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded.title, "test")
        self.assertEqual(len(loaded.events), 1)

        detail = get_session_detail(session_id)
        self.assertIsNotNone(detail)
        assert detail is not None
        self.assertEqual(detail["session_id"], session_id)


class TestPlanner(unittest.TestCase):
    def test_should_plan_long_goal_with_keyword(self):
        with patch("agent.planner.get_settings") as mock_settings:
            settings = MagicMock()
            settings.enable_planning = True
            settings.planning_min_chars = 80
            settings.planning_require_keyword = True
            mock_settings.return_value = settings
            goal = "首先分析日志然后修复问题，" + ("x" * 80)
            self.assertTrue(should_plan(goal))

    def test_parse_subtasks_json(self):
        content = '{"subtasks": ["a", "b"]}'
        self.assertEqual(_parse_subtasks(content), ["a", "b"])


class TestFingerprint(unittest.TestCase):
    def test_stable_fingerprint(self):
        fp1 = tool_fingerprint("read_file", {"path": "a.txt"})
        fp2 = tool_fingerprint("read_file", {"path": "a.txt"})
        self.assertEqual(fp1, fp2)


if __name__ == "__main__":
    unittest.main()
