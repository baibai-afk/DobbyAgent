"""Tests for session token budgeting and complexity-aware model routing."""

import unittest
from unittest.mock import patch

from agent.budget import BudgetStatus, session_budget_status
from agent.config import reset_settings
from agent.memory import AgentEvent, TaskMemory
from agent.tools.base import ToolRegistry


def _drain(gen):
    events = []
    try:
        while True:
            events.append(next(gen))
    except StopIteration as stop:
        return events, stop.value


def _mem_with_tokens(tokens: int) -> TaskMemory:
    mem = TaskMemory()
    mem.record_event(
        AgentEvent(type="usage", content="", metadata={"completion_tokens": tokens})
    )
    return mem


class TestBudgetStatus(unittest.TestCase):
    def test_unlimited_when_limit_zero(self) -> None:
        status = BudgetStatus(used=999_999, limit=0, warn_pct=80, action="warn")
        self.assertFalse(status.enforced)
        self.assertFalse(status.exceeded)
        self.assertFalse(status.warning)

    def test_pct_and_warning(self) -> None:
        status = BudgetStatus(used=8500, limit=10000, warn_pct=80, action="warn")
        self.assertEqual(status.pct, 85)
        self.assertTrue(status.warning)
        self.assertFalse(status.exceeded)

    def test_exceeded_actions(self) -> None:
        warn = BudgetStatus(used=10_000, limit=10_000, warn_pct=80, action="warn")
        self.assertTrue(warn.exceeded)
        self.assertFalse(warn.warning)
        self.assertFalse(warn.should_stop)

        downgrade = BudgetStatus(used=10_000, limit=10_000, warn_pct=80, action="downgrade")
        self.assertTrue(downgrade.should_downgrade)
        self.assertFalse(downgrade.should_stop)

        stop = BudgetStatus(used=10_000, limit=10_000, warn_pct=80, action="stop")
        self.assertTrue(stop.should_stop)
        self.assertFalse(stop.should_downgrade)

    def test_status_reads_settings(self) -> None:
        mem = _mem_with_tokens(4000)
        with patch("agent.config.get_settings") as gs:
            gs.return_value.session_token_budget = 8_000
            gs.return_value.session_budget_warn_pct = 50
            gs.return_value.session_budget_action = "stop"
            status = session_budget_status(mem)
        self.assertEqual(status.used, 4000)
        self.assertEqual(status.limit, 8000)
        self.assertEqual(status.action, "stop")
        self.assertTrue(status.warning)

    def test_status_clamps_bad_action(self) -> None:
        mem = _mem_with_tokens(1)
        with patch("agent.config.get_settings") as gs:
            gs.return_value.session_token_budget = 100
            gs.return_value.session_budget_warn_pct = 80
            gs.return_value.session_budget_action = "explode"
            status = session_budget_status(mem)
        self.assertEqual(status.action, "warn")


class TestLoopBudgetGate(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def _loop(self):
        from agent.loop import AgentLoop

        with patch("agent.loop.LLMClient"):
            return AgentLoop(registry=ToolRegistry())

    def _settings(self, *, limit: int, action: str, warn_pct: int = 80):
        gs = patch("agent.config.get_settings")
        mock = gs.start()
        mock.return_value.session_token_budget = limit
        mock.return_value.session_budget_warn_pct = warn_pct
        mock.return_value.session_budget_action = action
        self.addCleanup(gs.stop)
        return mock

    def test_warning_is_emitted_once(self) -> None:
        mem = _mem_with_tokens(9000)
        loop = self._loop()
        self._settings(limit=10_000, action="warn")
        first, _ = _drain(loop._enforce_session_budget(mem, 1))
        second, _ = _drain(loop._enforce_session_budget(mem, 2))
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0].metadata.get("action"), "warn")
        self.assertEqual(second, [])
        self.assertTrue(mem.budget_warned)

    def test_no_event_under_threshold(self) -> None:
        mem = _mem_with_tokens(1000)
        loop = self._loop()
        self._settings(limit=10_000, action="warn")
        events, _ = _drain(loop._enforce_session_budget(mem, 1))
        self.assertEqual(events, [])

    def test_downgrade_sets_flag_once(self) -> None:
        mem = _mem_with_tokens(12_000)
        loop = self._loop()
        self._settings(limit=10_000, action="downgrade")
        first, _ = _drain(loop._enforce_session_budget(mem, 1))
        second, _ = _drain(loop._enforce_session_budget(mem, 2))
        self.assertTrue(mem.budget_downgraded)
        self.assertFalse(mem.budget_stopped)
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])

    def test_stop_sets_flag_and_emits_final(self) -> None:
        mem = _mem_with_tokens(12_000)
        loop = self._loop()
        self._settings(limit=10_000, action="stop")
        events, _ = _drain(loop._enforce_session_budget(mem, 1))
        finals, _ = _drain(loop._finalize_budget_stop(mem, 1))
        self.assertTrue(mem.budget_stopped)
        self.assertEqual(events[0].metadata.get("action"), "stop")
        self.assertEqual(len(finals), 1)
        self.assertEqual(finals[0].type, "final")
        self.assertEqual(finals[0].metadata.get("via"), "budget_stop")

    def test_disabled_budget_is_silent(self) -> None:
        mem = _mem_with_tokens(999_999)
        loop = self._loop()
        self._settings(limit=0, action="stop")
        events, _ = _drain(loop._enforce_session_budget(mem, 1))
        self.assertEqual(events, [])
        self.assertFalse(mem.budget_stopped)


class TestComplexityRouting(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def _pick(self, **kwargs):
        from agent.routing.model_router import pick_model

        defaults = dict(
            step=3,
            tool_calls=None,
            last_error=False,
            session_goal=None,
            current_model="base-model",
        )
        defaults.update(kwargs)
        with patch("agent.routing.model_router.get_settings") as gs:
            gs.return_value.routing_enabled = True
            gs.return_value.routing_fast_model = "fast-model"
            gs.return_value.routing_heavy_model = "heavy-model"
            gs.return_value.default_model = "base-model"
            gs.return_value.routing_budget_block_pct = 80
            gs.return_value.task_complexity_complex_threshold = 6
            return pick_model(**defaults)

    def test_force_fast_wins(self) -> None:
        self.assertEqual(self._pick(force_fast=True, last_error=True), "fast-model")

    def test_complex_task_uses_heavy_model(self) -> None:
        self.assertEqual(self._pick(complexity_score=8), "heavy-model")

    def test_simple_task_stays_fast(self) -> None:
        self.assertEqual(self._pick(complexity_score=0, step=1), "fast-model")

    def test_error_uses_heavy_model(self) -> None:
        self.assertEqual(self._pick(last_error=True), "heavy-model")

    def test_heavy_tool_uses_heavy_model(self) -> None:
        self.assertEqual(
            self._pick(tool_calls=[{"name": "write_file"}]), "heavy-model"
        )

    def test_empty_alternates_fall_back_to_default(self) -> None:
        from agent.routing.model_router import pick_model

        with patch("agent.routing.model_router.get_settings") as gs:
            gs.return_value.routing_enabled = True
            gs.return_value.routing_fast_model = ""
            gs.return_value.routing_heavy_model = ""
            gs.return_value.default_model = "only-model"
            gs.return_value.routing_budget_block_pct = 80
            gs.return_value.task_complexity_complex_threshold = 6
            picked = pick_model(
                step=1,
                tool_calls=None,
                last_error=False,
                session_goal=None,
                current_model="only-model",
            )
        self.assertEqual(picked, "only-model")

    def test_routing_disabled_keeps_current(self) -> None:
        from agent.routing.model_router import pick_model

        with patch("agent.routing.model_router.get_settings") as gs:
            gs.return_value.routing_enabled = False
            gs.return_value.default_model = "base-model"
            picked = pick_model(
                step=5,
                tool_calls=[{"name": "write_file"}],
                last_error=True,
                session_goal=None,
                current_model="base-model",
                complexity_score=99,
            )
        self.assertEqual(picked, "base-model")


if __name__ == "__main__":
    unittest.main()
