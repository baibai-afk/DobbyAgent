import unittest

from agent.config import reset_settings
from agent.loop import (
    STUCK_ABORT_STEPS,
    STUCK_REPORT_STEPS,
    STUCK_WARN_STEPS,
    _maybe_report_stuck,
    _stuck_nudge,
    _stuck_report_body,
)
from agent.memory import AgentEvent, TaskMemory
from agent.tools.base import ToolRegistry


def _drain(gen):
    events = []
    try:
        while True:
            events.append(next(gen))
    except StopIteration:
        pass
    return events


def _failure(mem: TaskMemory, step: int, tool: str = "run_command", detail: str = "boom") -> None:
    mem.record_event(
        AgentEvent(
            type="tool_result",
            content=detail,
            metadata={"step": step, "tool": tool, "success": False},
        )
    )


def _success(mem: TaskMemory, step: int, tool: str = "read_file") -> None:
    mem.record_event(
        AgentEvent(
            type="tool_result",
            content="ok",
            metadata={"step": step, "tool": tool, "success": True},
        )
    )


class TestStuckEscalation(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        self.registry = ToolRegistry()

    def _run_steps(self, mem: TaskMemory, count: int, **failure_kwargs):
        """Simulate `count` consecutive unproductive steps (one observation each)."""
        events = []
        for step in range(1, count + 1):
            _failure(mem, step, **failure_kwargs)
            events = _drain(_maybe_report_stuck(mem, step, "goal", self.registry))
        return events

    def test_success_resets_counter(self) -> None:
        mem = TaskMemory()
        _failure(mem, 1)
        _drain(_maybe_report_stuck(mem, 1, "goal", self.registry))
        self.assertEqual(mem.stuck_steps, 1)
        _success(mem, 2)
        _drain(_maybe_report_stuck(mem, 2, "goal", self.registry))
        self.assertEqual(mem.stuck_steps, 0)

    def test_warn_at_threshold(self) -> None:
        mem = TaskMemory()
        events = self._run_steps(mem, STUCK_WARN_STEPS)
        self.assertTrue(any(e.metadata.get("phase") == "stuck" for e in events))
        self.assertFalse(mem.stuck_aborted)
        self.assertEqual(mem.messages[-1]["role"], "user")
        self.assertIn("[stuck]", mem.messages[-1]["content"])

    def test_report_at_higher_threshold(self) -> None:
        mem = TaskMemory()
        events = self._run_steps(mem, STUCK_REPORT_STEPS)
        self.assertTrue(any(e.metadata.get("reports") for e in events))
        self.assertIn("finish_task", mem.messages[-1]["content"])

    def test_abort_emits_final_report(self) -> None:
        mem = TaskMemory()
        mem.add_user_message("fix the parser bug")
        events = self._run_steps(
            mem, STUCK_ABORT_STEPS, tool="edit_file", detail="old_string not found"
        )
        finals = [e for e in events if e.type == "final"]
        self.assertEqual(len(finals), 1)
        self.assertIn("fix the parser bug", finals[0].content)
        self.assertIn("edit_file", finals[0].content)
        self.assertTrue(mem.stuck_aborted)

    def test_no_double_abort(self) -> None:
        mem = TaskMemory()
        mem.stuck_aborted = True
        _failure(mem, 1)
        events = _drain(_maybe_report_stuck(mem, 1, "goal", self.registry))
        self.assertEqual(events, [])

    def test_subagent_never_reports(self) -> None:
        mem = TaskMemory()
        mem.subagent_depth = 1
        for step in range(1, STUCK_ABORT_STEPS + 1):
            _failure(mem, step)
        events = _drain(_maybe_report_stuck(mem, STUCK_ABORT_STEPS, "goal", self.registry))
        self.assertEqual(events, [])
        self.assertFalse(mem.stuck_aborted)


class TestStuckText(unittest.TestCase):
    def test_nudge_kinds_differ(self) -> None:
        warn = _stuck_nudge("warn", 3)
        report = _stuck_nudge("report", 6)
        self.assertIn("[stuck]", warn)
        self.assertIn("[stuck]", report)
        self.assertNotEqual(warn, report)
        self.assertIn("finish_task", report)

    def test_report_body_is_localized_and_lists_failures(self) -> None:
        mem = TaskMemory()
        mem.client_locale = "zh"
        mem.add_user_message("升级依赖")
        mem.stuck_steps = 9
        _failure(mem, 1, tool="run_command", detail="npm ERR! not found")
        body = _stuck_report_body(mem, 9)
        self.assertIn("升级依赖", body)
        self.assertIn("run_command", body)


if __name__ == "__main__":
    unittest.main()
