"""Tests for agent priority optimizations (excluding model routing)."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from agent.config import get_settings, reset_settings
from agent.llm import LLMClient
from agent.loop import _looks_like_simple_qa, _tool_schemas_for_step
from agent.memory import AgentEvent, TaskMemory
from agent.tools.base import Tool, ToolRegistry, ToolResult
from agent.tools.shell import RunCommandTool


class DummyTool(Tool):
    name = "dummy"
    description = "dummy"

    def parameters_schema(self):
        return {"type": "object", "properties": {}}

    def run(self, **kwargs):
        return ToolResult(success=True, output="ok")


class TestSimpleQaTools(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_simple_qa_chinese(self) -> None:
        self.assertTrue(_looks_like_simple_qa("什么是 Python？"))
        self.assertFalse(_looks_like_simple_qa("修这个 bug"))

    def test_tool_schemas_none_for_simple_qa_step1(self) -> None:
        registry = ToolRegistry()
        for name in ("read_file", "write_file", "finish_task"):
            tool = DummyTool()
            tool.name = name
            registry.register(tool)
        mem = TaskMemory()
        schemas = _tool_schemas_for_step(
            mem,
            goal="什么是 REST API？",
            step=1,
            registry=registry,
            subagent_mode=False,
        )
        self.assertIsNone(schemas)

    def test_factual_qa_gets_web_search_tools(self) -> None:
        registry = ToolRegistry()
        for name in ("finish_task", "ask_user", "web_search", "extract_page", "read_file"):
            tool = DummyTool()
            tool.name = name
            registry.register(tool)
        mem = TaskMemory()
        with patch.object(get_settings(), "web_search_enabled", True):
            schemas = _tool_schemas_for_step(
                mem,
                goal="三角洲行动是什么游戏？",
                step=1,
                registry=registry,
                subagent_mode=False,
            )
        self.assertIsNotNone(schemas)
        names = {s["function"]["name"] for s in schemas or []}
        self.assertIn("web_search", names)
        self.assertIn("finish_task", names)


class TestEventCompaction(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def test_drops_old_ephemeral_keeps_final(self) -> None:
        settings = get_settings()
        settings.session_events_soft_limit = 5
        mem = TaskMemory()
        mem.record_event(AgentEvent(type="final", content="answer"))
        for i in range(20):
            mem.record_event(AgentEvent(type="status", content=f"s{i}"))
        self.assertLessEqual(len(mem.events), 5)
        self.assertTrue(any(e.type == "final" for e in mem.events))


class TestShellStreamOutput(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    @patch("agent.tools.shell.subprocess.Popen")
    @patch("agent.tools.shell.get_settings")
    def test_emits_stdout_chunks(self, mock_settings, mock_popen) -> None:
        settings = MagicMock()
        settings.shell_timeout = 30
        settings.docker_enabled = False
        settings.resolve_workspace.return_value = "."
        mock_settings.return_value = settings

        class FakeStream:
            def __init__(self, lines: list[str]) -> None:
                self._lines = list(lines)

            def readline(self) -> str:
                if not self._lines:
                    return ""
                return self._lines.pop(0)

        proc = MagicMock()
        proc.stdout = FakeStream(["line1\n", "line2\n", ""])
        proc.stderr = FakeStream([""])
        proc.poll.side_effect = [None, None, 0]
        proc.returncode = 0
        mock_popen.return_value = proc

        mem = TaskMemory()
        chunks: list[str] = []
        mem.tool_output_sink = lambda ev: chunks.append(ev.content)

        tool = RunCommandTool()
        result = tool.run("echo test", memory=mem)
        self.assertTrue(result.success)
        self.assertGreaterEqual(len(chunks), 1)
        self.assertIn("line1", "".join(chunks))


class TestLlmPreparedSkip(unittest.TestCase):
    def test_stream_complete_accepts_prepared_flag(self) -> None:
        client = LLMClient(model="gpt-4o-mini")
        # Smoke: prepared=True should not require repair path when messages already shaped.
        with patch("agent.llm.completion") as mock_completion:
            mock_completion.return_value = iter([])
            with patch("agent.llm._build_streamed_message") as mock_msg:
                mock_msg.return_value = MagicMock(content="", tool_calls=[])
                list(
                    client.stream_complete(
                        [{"role": "user", "content": "hi"}],
                        memory=None,
                        prepared=True,
                    )
                )
            kwargs = mock_completion.call_args.kwargs
            self.assertEqual(kwargs["messages"], [{"role": "user", "content": "hi"}])


if __name__ == "__main__":
    unittest.main()
