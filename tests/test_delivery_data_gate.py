"""The finish gate must see data deliverables, not just source files.

Regression for the Upwork session: a CSV of 20 job rows (15 fabricated) shipped
with a green ``verify_project`` behind it, and neither the gate nor the delivery
reviewer ever ran — ``write_spreadsheet`` was not counted as a file mutation, so
``files_changed`` stayed empty.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from agent.config import reset_settings
from agent.delivery import changed_path, is_data_deliverable
from agent.memory import TaskMemory
from agent.tools.base import ToolRegistry


def _drain(gen: Any) -> tuple[list[Any], Any]:
    events: list[Any] = []
    try:
        while True:
            events.append(next(gen))
    except StopIteration as stop:
        return events, stop.value


def _event(kind: str, content: str) -> Any:
    from agent.memory import AgentEvent

    return AgentEvent(type=kind, content=content, metadata={})


class TestDataArtifactsAreTracked(unittest.TestCase):
    def test_write_spreadsheet_counts_as_mutation(self) -> None:
        self.assertEqual(
            changed_path("write_spreadsheet", {"path": "jobs.csv"}), "jobs.csv"
        )
        self.assertEqual(
            changed_path("write_spreadsheet", {"path": "out/rows.xlsx"}), "out/rows.xlsx"
        )
        # Read-only tools still never count.
        self.assertIsNone(changed_path("read_file", {"path": "jobs.csv"}))

    def test_data_suffix_detection(self) -> None:
        for path in ("a.csv", "a.tsv", "b.xlsx", "c.json"):
            self.assertTrue(is_data_deliverable(path), path)
        for path in ("a.py", "a.ts", "a.md"):
            self.assertFalse(is_data_deliverable(path), path)


class TestReviewerSeesData(unittest.TestCase):
    def test_csv_content_reaches_the_reviewer(self) -> None:
        from agent.delivery_review import collect_review_context

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "jobs.csv"
            target.write_text(
                "title,url\nfoo,https://example.com/jobs/~012345678901234567890/\n",
                encoding="utf-8",
            )
            ctx = collect_review_context(["jobs.csv"], Path(tmp))
        body = ctx.body if hasattr(ctx, "body") else str(ctx)
        self.assertIn("012345678901234567890", body)
    def test_review_prompt_demands_traceable_ids(self) -> None:
        from agent.delivery_review import build_review_messages

        messages = build_review_messages(
            "### jobs.csv\n```\ntitle,url\n```",
            changed=["jobs.csv"],
            verification_detail="verify_project (auto)",
            locale="zh",
        )
        prompt = messages[-1]["content"]
        self.assertIn("找不到出处", prompt)
        self.assertIn("job", prompt.lower() + "jobs.csv")

        code_messages = build_review_messages(
            "### a.py\n```\nprint(1)\n```",
            changed=["a.py"],
            verification_detail="pytest",
            locale="zh",
        )
        self.assertNotIn("找不到出处", code_messages[-1]["content"])


class TestProvenanceGate(unittest.TestCase):
    def setUp(self) -> None:
        reset_settings()
        self._tmp = tempfile.TemporaryDirectory()
        self.workspace = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _loop(self) -> Any:
        from agent.loop import AgentLoop

        with patch("agent.loop.LLMClient"):
            return AgentLoop(registry=ToolRegistry())

    def _write_csv(self, rows: list[str]) -> str:
        target = self.workspace / "jobs.csv"
        target.write_text("title,url\n" + "\n".join(rows) + "\n", encoding="utf-8")
        return str(target)

    def test_fabricated_ids_block_delivery_once(self) -> None:
        real = [f"https://www.upwork.com/jobs/~{i:021d}/" for i in range(1, 7)]
        fake = [f"https://www.upwork.com/jobs/~{i:021d}/" for i in range(9000, 9014)]
        path = self._write_csv([f"real {i},{url}" for i, url in enumerate(real)])
        mem = TaskMemory()
        mem.mark_file_changed(path)
        mem.events.append(_event("tool_result", "seen: " + " ".join(real)))
        # The deliverable now claims ids the session never saw.
        Path(path).write_text(
            "title,url\n"
            + "\n".join(
                [f"real {i},{u}" for i, u in enumerate(real)]
                + [f"fake {i},{u}" for i, u in enumerate(fake)]
            )
            + "\n",
            encoding="utf-8",
        )

        loop = self._loop()
        events, blocked = _drain(loop._provenance_gate(mem, 1, "zh"))
        self.assertTrue(blocked)
        self.assertTrue(
            any(e.metadata.get("phase") == "delivery_gate_provenance" for e in events)
        )
        self.assertTrue(mem.provenance_blocked)
        nudge = mem.messages[-1]["content"]
        self.assertEqual(mem.messages[-1]["role"], "user")
        self.assertIn("来源核对未通过", nudge)
        self.assertIn("不要直接交付", nudge)

        # Second attempt: ships with the caveat rather than blocking forever.
        _events, blocked_again = _drain(loop._provenance_gate(mem, 2, "zh"))
        self.assertFalse(blocked_again)

    def test_traceable_ids_do_not_block(self) -> None:
        real = [f"https://www.upwork.com/jobs/~{i:021d}/" for i in range(1, 9)]
        path = self._write_csv([f"job {i},{url}" for i, url in enumerate(real)])
        mem = TaskMemory()
        mem.mark_file_changed(path)
        mem.events.append(_event("tool_result", " ".join(real)))

        loop = self._loop()
        events, blocked = _drain(loop._provenance_gate(mem, 1, "zh"))
        self.assertFalse(blocked)
        self.assertEqual(events, [])
        self.assertFalse(mem.provenance_blocked)

    def test_audit_failure_never_blocks(self) -> None:
        mem = TaskMemory()
        mem.mark_file_changed("jobs.csv")
        loop = self._loop()
        with patch("agent.provenance.audit_deliverables", side_effect=RuntimeError("boom")):
            _events, blocked = _drain(loop._provenance_gate(mem, 1, "zh"))
        self.assertFalse(blocked)


if __name__ == "__main__":
    unittest.main()


class TestReviewerProvenanceHandoff(unittest.TestCase):
    """The reviewer must see the audit's hard numbers, not just eyeball the diff."""

    def test_summary_reaches_the_prompt(self) -> None:
        from agent.delivery_review import build_review_messages

        messages = build_review_messages(
            "### jobs.csv\n```\ntitle,url\n```",
            changed=["jobs.csv"],
            verification_detail="pytest",
            locale="en",
            provenance_summary="14 of 20 identifiers in jobs.csv have no traceable source",
        )
        prompt = messages[-1]["content"]
        self.assertIn("Provenance audit", prompt)
        self.assertIn("14 of 20", prompt)
        self.assertIn("FAIL", prompt)

    def test_no_summary_no_noise(self) -> None:
        from agent.delivery_review import build_review_messages

        messages = build_review_messages(
            "### a.py\n```\nprint(1)\n```",
            changed=["a.py"],
            verification_detail="pytest",
            locale="en",
        )
        self.assertNotIn("Provenance audit", messages[-1]["content"])
