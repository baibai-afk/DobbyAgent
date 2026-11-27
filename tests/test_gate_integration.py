"""Loop-level regression: the finish gate must catch a fabricated table end to end.

Unit tests cover the pieces; this drives a real AgentLoop with a scripted LLM
through the exact sequence that shipped fabricated rows in the 2026-11-06
Upwork session: read a source dump, write a CSV via write_spreadsheet (partly
invented), then call finish_task. The provenance gate must block the first
finish, and the shipped final answer must carry the system caveat.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from agent.config import reset_settings
from agent.memory import TaskMemory
from agent.registry_factory import _register_core_tools
from agent.tools.base import ToolRegistry
from agent.tools.file import ReadFileTool
from agent.tools.finish import FinishTaskTool
from agent.tools.spreadsheet_tools import WriteSpreadsheetTool

REAL_IDS = [f"0221183{i:05d}3778314082160{i}" for i in range(6)]
FAKE_IDS = [f"0999999{i:05d}9999999999999{i}" for i in range(14)]
SUMMARY = "全部来自 upwork.com 实时抓取，逐一确认。"


def _payload(*tool_calls: dict[str, Any]) -> dict[str, Any]:
    return {
        "content": "",
        "tool_calls": [
            {"id": f"c{i}", "name": call["name"], "arguments": call["arguments"]}
            for i, call in enumerate(tool_calls)
        ],
        "usage": {"completion_tokens": 5},
        "cost": 0,
    }


class _ScriptedLLM:
    """Plays the agent that fabricated half a table and tried to ship it."""

    def __init__(self, sequence: list[dict[str, Any]]) -> None:
        self.sequence = sequence
        self.calls = 0
        self.model = "fake-model"

    def complete(self, messages, tools=None, *, memory=None, prepared=False):
        payload = self.sequence[min(self.calls, len(self.sequence) - 1)]
        self.calls += 1
        return payload

    def stream_complete(self, messages, tools=None, *, memory=None, prepared=False):
        from agent.llm import StreamChunk

        payload = self.complete(messages, tools, memory=memory, prepared=prepared)
        yield StreamChunk(text=payload.get("content", ""), done=True, final=payload)


class TestGateIntegration(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        self._tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self._tmp.name)
        source = [{"title": f"Real Job {i}", "url": f"https://www.upwork.com/jobs/~{REAL_IDS[i]}/"} for i in range(6)]
        (self.workspace / "source.json").write_text(json.dumps(source), encoding="utf-8")

        csv_rows = [
            {"#": n + 1, "Job Title": f"Real Job {n}", "Upwork URL": f"https://www.upwork.com/jobs/~{job_id}/"}
            for n, job_id in enumerate(REAL_IDS)
        ] + [
            {"#": i, "Job Title": f"Invented Job {i}", "Upwork URL": f"https://www.upwork.com/jobs/~{FAKE_IDS[i - 7]}/"}
            for i in range(7, 21)
        ]

        self.sequence = [
            _payload({"name": "read_file", "arguments": {"path": "source.json"}}),
            _payload({"name": "write_spreadsheet", "arguments": {"path": "jobs.csv", "rows": csv_rows}}),
            _payload({"name": "finish_task", "arguments": {"summary": SUMMARY}}),
            _payload({"name": "finish_task", "arguments": {"summary": SUMMARY}}),
            _payload({"name": "finish_task", "arguments": {"summary": SUMMARY}}),
            _payload({"name": "finish_task", "arguments": {"summary": SUMMARY}}),
        ]

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self) -> tuple[TaskMemory, list[Any]]:
        from agent.loop import AgentLoop
        from agent.config import get_settings

        registry = ToolRegistry()
        _register_core_tools(registry)
        # Only the tools the scenario needs: no verify_project, so the gate's
        # auto-verify path is skipped (like the original session's workspace).
        for cls in (ReadFileTool, WriteSpreadsheetTool, FinishTaskTool):
            registry._tools[cls.name] = cls()

        mem = TaskMemory(session_id="gate-integration")
        # Approval flow is out of scope here; the scenario needs the tools to run.
        mem.trust_non_whitelist_commands = True
        with patch("agent.loop.LLMClient", return_value=_ScriptedLLM(self.sequence)), patch.object(
            type(get_settings()), "resolve_workspace", return_value=self.workspace
        ):
            loop = AgentLoop(registry=registry)
            events = list(loop.run_stream("在 upwork 上找 20 个任务", memory=mem))
        return mem, events

    def test_provenance_gate_blocks_first_finish(self) -> None:
        mem, events = self._run()
        phases = [e.metadata.get("phase") for e in events if e.type == "status"]
        self.assertIn("delivery_gate_provenance", phases)
        # The internal repair instruction reached the model as a hidden user turn.
        nudges = [m["content"] for m in mem.messages if m["role"] == "user" and "[agent-internal]" in m["content"]]
        self.assertTrue(any("Provenance check failed" in n or "来源核对未通过" in n for n in nudges))
        # ...and the fabricated file was really written.
        self.assertTrue((self.workspace / "jobs.csv").is_file())

    def test_shipped_final_carries_caveat(self) -> None:
        mem, events = self._run()
        finals = [e for e in events if e.type == "final"]
        self.assertTrue(finals)
        body = finals[-1].content
        self.assertIn("来源核对未通过", body)
        self.assertIn("字段级核对", body)
        self.assertIn("Invented Job", body)
        self.assertIn(SUMMARY, body)
