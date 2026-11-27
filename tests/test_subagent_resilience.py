"""Sub-agent resilience: empty completions and runaway runs.

Both regressions here were reported from the desktop app as "sub-agents keep
returning an empty result / timing out":

* An empty model completion used to crash the child loop with
  ``UnboundLocalError: agent_msg`` (a function-local import that never ran in
  subagent mode). ``_execute_subagent`` swallowed the exception, so the parent
  received ``success=False`` with an *empty* summary and an unhelpful error.
* Nothing bounded a subagent's total runtime, so one wedged run could hang the
  entire parent turn (and every sibling when spawned in parallel).
"""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from agent import config as config_mod
from agent.llm import StreamChunk
from agent.memory import TaskMemory
from agent.multi.runner import SubagentSpec, run_subagent, run_subagents_parallel

EMPTY_COMPLETION: dict = {"content": "", "tool_calls": [], "usage": {}, "cost": 0.0}


def _finish_completion(summary: str) -> dict:
    return {
        "content": summary,
        "tool_calls": [
            {
                "id": "call-1",
                "name": "finish_task",
                "arguments": json.dumps({"summary": summary}),
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        "cost": 0.001,
    }


class _ScriptedLLM:
    """Returns a fixed payload sequence, repeating the last entry forever."""

    sequence: list[dict] = [EMPTY_COMPLETION]
    per_call_delay = 0.0
    instances: list["_ScriptedLLM"] = []

    def __init__(self, model: str | None = None) -> None:
        self.model = model or "fake-model"
        self.calls = 0
        type(self).instances.append(self)

    def _next(self) -> dict:
        payload = self.sequence[min(self.calls, len(self.sequence) - 1)]
        self.calls += 1
        if self.per_call_delay:
            time.sleep(self.per_call_delay)
        return payload

    def complete(self, messages, tools=None, *, memory=None, prepared=False):
        return self._next()

    def stream_complete(self, messages, tools=None, *, memory=None, prepared=False):
        payload = self._next()
        yield StreamChunk(text=payload.get("content", ""), done=True, final=payload)


class _SubagentResilience(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._previous_settings = config_mod._settings
        config_mod.reset_settings()
        config_mod._settings = config_mod.Settings().model_copy(
            update={
                "workspace_root": Path(self._tmp.name),
                "trace_enabled": False,
            }
        )
        _ScriptedLLM.instances = []
        _ScriptedLLM.per_call_delay = 0.0
        _ScriptedLLM.sequence = [EMPTY_COMPLETION]

    def tearDown(self) -> None:
        config_mod._settings = self._previous_settings
        self._tmp.cleanup()

    def _run(self, *, timeout_s: int | None = None, role: str = "explorer"):
        if timeout_s is not None:
            config_mod._settings = config_mod.get_settings().model_copy(
                update={"subagent_timeout_s": timeout_s}
            )
        parent = TaskMemory(session_id="parent-session", subagent_depth=0)
        with patch("agent.loop.LLMClient", _ScriptedLLM):
            result = run_subagent(
                task="find the entry point",
                role=role,
                parent_memory=parent,
            )
        return result, parent


class TestEmptyCompletionHandling(_SubagentResilience):
    def test_empty_completion_does_not_crash_or_return_a_blank_summary(self) -> None:
        result, _parent = self._run()

        self.assertFalse(result.success)
        self.assertTrue(result.summary.strip(), "empty result reached the parent")
        self.assertNotIn("UnboundLocalError", result.summary)
        self.assertNotIn("UnboundLocalError", result.error or "")

    def test_empty_completion_is_retried_a_bounded_number_of_times(self) -> None:
        self._run()

        self.assertEqual(_ScriptedLLM.instances[0].calls, 3)  # 1 attempt + 2 retries

    def test_transient_empty_completion_recovers(self) -> None:
        _ScriptedLLM.sequence = [
            EMPTY_COMPLETION,
            EMPTY_COMPLETION,
            _finish_completion("entry point is main.py"),
        ]

        result, _parent = self._run()

        self.assertTrue(result.success, result.summary)
        self.assertIn("main.py", result.summary)

    def test_retries_do_not_leak_into_parent_usage_twice(self) -> None:
        _ScriptedLLM.sequence = [
            EMPTY_COMPLETION,
            _finish_completion("done"),
        ]

        _result, parent = self._run()

        usage_events = [e for e in parent.events if e.type == "usage"]
        self.assertLessEqual(len(usage_events), 1, "usage counted per retry attempt")


class TestSubagentTimeout(_SubagentResilience):
    def test_runaway_subagent_is_stopped_by_the_budget(self) -> None:
        _ScriptedLLM.per_call_delay = 1.0

        started = time.monotonic()
        result, _parent = self._run(timeout_s=2)
        elapsed = time.monotonic() - started

        self.assertFalse(result.success)
        self.assertLess(elapsed, 12.0, "budget did not bound the subagent run")
        self.assertIn("2s", result.error or "", "timeout reason was not reported")

    def test_timeout_keeps_partial_output_when_available(self) -> None:
        # Keeps taking steps (tool call + narration) so it runs past the budget.
        _ScriptedLLM.sequence = [
            {
                "content": "half-way finding",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "name": "list_directory",
                        "arguments": json.dumps({"path": "."}),
                    }
                ],
                "usage": {},
                "cost": 0.0,
            }
        ]
        _ScriptedLLM.per_call_delay = 1.0

        result, _parent = self._run(timeout_s=2)

        self.assertFalse(result.success)
        self.assertIn("half-way finding", result.summary)

    def test_zero_disables_the_budget(self) -> None:
        _ScriptedLLM.sequence = [_finish_completion("done")]

        result, _parent = self._run(timeout_s=0)

        self.assertTrue(result.success)

    def test_parallel_batch_survives_a_runaway_sibling(self) -> None:
        _ScriptedLLM.per_call_delay = 0.4

        config_mod._settings = config_mod.get_settings().model_copy(
            update={"subagent_timeout_s": 2, "subagent_max_parallel": 2}
        )
        parent = TaskMemory(session_id="parent-session", subagent_depth=0)
        started = time.monotonic()
        with patch("agent.loop.LLMClient", _ScriptedLLM):
            results = run_subagents_parallel(
                [SubagentSpec(task="a", role="explorer"), SubagentSpec(task="b", role="explorer")],
                parent_memory=parent,
            )
        elapsed = time.monotonic() - started

        self.assertEqual(len(results), 2)
        self.assertTrue(all(not r.success for r in results))
        self.assertLess(elapsed, 20.0, "parallel batch was not bounded by the budget")


class TestSubagentApprovalChannel(_SubagentResilience):
    """A sub-agent has no user channel, so a blocked approval must be actionable.

    Reported symptom: sub-agents came back ``success=False`` with the opaque
    "Subagent paused waiting for user interaction." — the parent could not tell
    what was blocked, and every step the child had already finished was dropped.
    """

    @staticmethod
    def _blocked_payload() -> list[dict]:
        return [
            {
                "content": "checking syntax first",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "name": "run_command",
                        "arguments": json.dumps({"command": "rm -rf build"}),
                    }
                ],
                "usage": {},
                "cost": 0.0,
            }
        ]

    def test_blocked_approval_names_the_tool_and_tells_the_parent_to_do_it(self) -> None:
        _ScriptedLLM.sequence = self._blocked_payload()

        result, _parent = self._run(role="coder")

        self.assertFalse(result.success)
        self.assertIn("run_command", result.summary)
        self.assertIn("run_command", result.error or "")
        self.assertNotIn("did not produce a final answer", result.error or "")
        self.assertNotIn("paused waiting for user interaction", result.summary)

    def test_blocked_approval_keeps_partial_progress(self) -> None:
        _ScriptedLLM.sequence = self._blocked_payload()

        result, _parent = self._run(role="coder")

        self.assertIn("checking syntax first", result.summary)

    def test_blocked_approval_does_not_emit_an_interactive_card(self) -> None:
        _ScriptedLLM.sequence = self._blocked_payload()

        result, parent = self._run(role="coder")

        interactive = [e for e in parent.events if e.type in {"approval_required", "user_question"}]
        self.assertEqual(
            interactive,
            [],
            "a sub-agent emitted an approval card the parent can never resume",
        )
        notices = [
            e
            for e in result.buffer.events
            if e.metadata.get("subagent_blocked") or e.metadata.get("sub_type") == "observe"
        ]
        self.assertTrue(notices, "blocked approval was not surfaced at all")

    def test_session_wide_trust_is_inherited_by_the_child(self) -> None:
        parent = TaskMemory(session_id="parent-session", subagent_depth=0)
        parent.trust_non_whitelist_commands = True
        _ScriptedLLM.sequence = [
            {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call-1",
                        "name": "run_command",
                        "arguments": json.dumps({"command": "echo hello"}),
                    }
                ],
                "usage": {},
                "cost": 0.0,
            },
            _finish_completion("command ran"),
        ]

        with patch("agent.loop.LLMClient", _ScriptedLLM):
            result = run_subagent(task="run echo", role="coder", parent_memory=parent)

        self.assertTrue(result.success, result.summary)
        self.assertIn("command ran", result.summary)


if __name__ == "__main__":
    unittest.main()