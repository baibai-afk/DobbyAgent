import unittest
from typing import Any
from unittest.mock import patch

from agent.config import reset_settings
from agent.delivery import (
    build_review_nudge,
    build_review_task,
    parse_review_verdict,
    review_reason,
)
from agent.delivery_review import ReviewOutcome
from agent.memory import TaskMemory
from agent.tools.base import Tool, ToolRegistry, ToolResult


def _drain(gen):
    events = []
    try:
        while True:
            events.append(next(gen))
    except StopIteration as stop:
        return events, stop.value


class _StubVerifyTool(Tool):
    name = "verify_project"
    description = "stub"

    def __init__(self) -> None:
        self.calls = 0

    def parameters_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}}

    def run(self, **_: Any) -> ToolResult:
        self.calls += 1
        return ToolResult(success=True, output="ok")


class TestReviewHelpers(unittest.TestCase):
    def test_parse_verdict(self) -> None:
        self.assertEqual(parse_review_verdict("...\nVERDICT: PASS"), "pass")
        self.assertEqual(parse_review_verdict("VERDICT: FAIL — broken import"), "fail")
        self.assertEqual(parse_review_verdict("all good"), "unknown")
        self.assertEqual(parse_review_verdict(None), "unknown")

    def test_review_task_mentions_files_and_format(self) -> None:
        text = build_review_task(["a.py", "b.py"], verification_detail="pytest passed")
        self.assertIn("a.py", text)
        self.assertIn("VERDICT: PASS", text)

    def test_review_reason_extracts_sentence(self) -> None:
        reason = review_reason("VERDICT: FAIL — missing null check in parse()")
        self.assertIn("missing null check", reason)

    def test_review_reason_fallback(self) -> None:
        self.assertTrue(review_reason("VERDICT: FAIL").strip())

    def test_nudge_mentions_reason(self) -> None:
        text = build_review_nudge(["a.py"], reason="broken import")
        self.assertIn("broken import", text)


class TestDeliveryReview(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()

    def _loop(self, registry: ToolRegistry):
        from agent.loop import AgentLoop

        with patch("agent.loop.LLMClient"):
            return AgentLoop(registry=registry)

    def _run(self, mem: TaskMemory, outcome: ReviewOutcome, *, enabled: bool = True):
        registry = ToolRegistry()
        registry.register(_StubVerifyTool())
        loop = self._loop(registry)
        with patch("agent.loop.get_settings") as mock_settings, patch(
            "agent.approval.requires_approval", return_value=False
        ), patch(
            "agent.tools.verify_project.detect_verify_command", return_value="python -m pytest"
        ), patch(
            "agent.delivery_review.run_delivery_review", return_value=outcome
        ) as review_mock:
            mock_settings.return_value.delivery_gate_enabled = True
            mock_settings.return_value.delivery_gate_reviewer_enabled = enabled
            mock_settings.return_value.delivery_gate_review_timeout = 60
            mock_settings.return_value.require_tool_approval = False
            mock_settings.return_value.resolve_workspace.return_value = None
            events, blocked = _drain(loop._delivery_gate(mem, 2))
        return events, blocked, review_mock

    def test_review_pass_allows_finish(self) -> None:
        mem = TaskMemory()
        mem.mark_file_changed("src/app.py")
        outcome = ReviewOutcome(verdict="pass", elapsed_ms=1200)
        events, blocked, review_mock = self._run(mem, outcome)
        self.assertFalse(blocked)
        self.assertEqual(review_mock.call_count, 1)
        self.assertTrue(mem.delivery_gate_reviewed)
        self.assertTrue(
            any(e.metadata.get("phase") == "delivery_gate_review" for e in events)
        )
        # The elapsed time is surfaced so the user can see how long the review took.
        self.assertTrue(
            any(e.metadata.get("elapsed_ms") == 1200 for e in events)
        )

    def test_review_fail_blocks_and_nudges(self) -> None:
        mem = TaskMemory()
        mem.mark_file_changed("src/app.py")
        outcome = ReviewOutcome(
            verdict="fail", reason="missing null check in parse()", elapsed_ms=800
        )
        _events, blocked, _ = self._run(mem, outcome)
        self.assertTrue(blocked)
        self.assertEqual(mem.messages[-1]["role"], "user")
        self.assertIn("missing null check", mem.messages[-1]["content"])

    def test_review_unknown_allows_finish(self) -> None:
        mem = TaskMemory()
        mem.mark_file_changed("src/app.py")
        outcome = ReviewOutcome(verdict="unknown", elapsed_ms=50)
        _events, blocked, _ = self._run(mem, outcome)
        self.assertFalse(blocked)

    def test_review_timeout_allows_finish(self) -> None:
        """A slow review must never block delivery."""
        mem = TaskMemory()
        mem.mark_file_changed("src/app.py")
        outcome = ReviewOutcome(
            verdict="unknown", note="timeout after 60s", elapsed_ms=60000
        )
        events, blocked, _ = self._run(mem, outcome)
        self.assertFalse(blocked)
        skipped = [
            e
            for e in events
            if e.metadata.get("phase") == "delivery_gate_review"
            and e.metadata.get("verdict") == "unknown"
        ]
        self.assertTrue(skipped)
        self.assertIn("timeout", skipped[-1].metadata.get("note", ""))

    def test_review_disabled_skips_review(self) -> None:
        mem = TaskMemory()
        mem.mark_file_changed("src/app.py")
        outcome = ReviewOutcome(verdict="fail", reason="nope")
        _events, blocked, review_mock = self._run(mem, outcome, enabled=False)
        self.assertFalse(blocked)
        self.assertEqual(review_mock.call_count, 0)

    def test_review_runs_only_once(self) -> None:
        mem = TaskMemory()
        mem.mark_file_changed("src/app.py")
        mem.delivery_gate_reviewed = True
        outcome = ReviewOutcome(verdict="fail", reason="nope")
        _events, blocked, review_mock = self._run(mem, outcome)
        self.assertFalse(blocked)
        self.assertEqual(review_mock.call_count, 0)


class TestOneShotReview(unittest.TestCase):
    """The single-shot reviewer itself: context building, timeout, parsing."""

    def test_collect_context_uses_diff_or_file_text(self) -> None:
        from agent.delivery_review import collect_review_context

        ctx = collect_review_context(["src/agent/delivery_review.py"], None)
        self.assertIn("delivery_review.py", ctx)

    def test_collect_context_missing_file_is_graceful(self) -> None:
        from agent.delivery_review import collect_review_context

        ctx = collect_review_context(["does/not/exist.py"], None)
        self.assertTrue(ctx)

    def test_context_is_bounded(self) -> None:
        from agent.delivery_review import collect_review_context

        ctx = collect_review_context(
            ["src/agent/loop.py"], None, max_chars=500
        )
        self.assertLess(len(ctx), 1200)

    def test_untracked_new_file_is_still_reviewable(self) -> None:
        """A brand-new file has no git diff; its text must be inlined instead."""
        import subprocess
        import tempfile
        from pathlib import Path

        from agent.delivery_review import collect_review_context_ex

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, capture_output=True, check=False)
            (root / "verify_upwork.py").write_text("print('ok')\n", encoding="utf-8")

            ctx = collect_review_context_ex(["verify_upwork.py"], root)

            self.assertTrue(ctx.has_content)
            self.assertIn("print('ok')", ctx.body)

    def test_review_prompt_requires_verdict_line(self) -> None:
        from agent.delivery_review import build_review_messages

        for locale in ("en", "zh"):
            msgs = build_review_messages(
                "body", changed=["a.py"], verification_detail="pytest ok", locale=locale
            )
            joined = "\n".join(m["content"] for m in msgs)
            self.assertIn("VERDICT: PASS", joined)
            self.assertIn("VERDICT: FAIL", joined)

    def test_run_review_parses_pass(self) -> None:
        from agent.delivery_review import run_delivery_review

        class _LLM:
            def complete(self, messages, tools=None, *, prepared=False):
                return {"content": "Looks fine.\nVERDICT: PASS"}

        outcome = run_delivery_review(
            llm=_LLM(), changed=["src/agent/delivery_review.py"], workspace=None, timeout_s=5
        )
        self.assertEqual(outcome.verdict, "pass")
        self.assertGreaterEqual(outcome.elapsed_ms, 0)

    def test_run_review_parses_fail_with_reason(self) -> None:
        from agent.delivery_review import run_delivery_review

        class _LLM:
            def complete(self, messages, tools=None, *, prepared=False):
                return {"content": "VERDICT: FAIL — broken import in loop.py"}

        outcome = run_delivery_review(
            llm=_LLM(), changed=["src/agent/delivery_review.py"], workspace=None, timeout_s=5
        )
        self.assertEqual(outcome.verdict, "fail")
        self.assertIn("broken import", outcome.reason)

    def test_run_review_timeout_degrades(self) -> None:
        import time

        from agent.delivery_review import run_delivery_review

        class _SlowLLM:
            def complete(self, messages, tools=None, *, prepared=False):
                time.sleep(2)
                return {"content": "VERDICT: PASS"}

        outcome = run_delivery_review(
            llm=_SlowLLM(), changed=["src/agent/delivery_review.py"], workspace=None, timeout_s=0.2
        )
        self.assertEqual(outcome.verdict, "unknown")
        self.assertIn("timeout", outcome.note)

    def test_run_review_error_degrades(self) -> None:
        from agent.delivery_review import run_delivery_review

        class _BrokenLLM:
            def complete(self, messages, tools=None, *, prepared=False):
                raise RuntimeError("boom")

        outcome = run_delivery_review(
            llm=_BrokenLLM(), changed=["src/agent/delivery_review.py"], workspace=None, timeout_s=5
        )
        self.assertEqual(outcome.verdict, "unknown")
        self.assertIn("boom", outcome.note)


if __name__ == "__main__":
    unittest.main()
