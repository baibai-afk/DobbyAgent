"""Tests for the capability baseline harness itself.

The suite needs a real model to be meaningful, but the *harness* must be
verifiable without one — otherwise a broken baseline silently reports bogus
numbers. These tests pin the suite definition and exercise the scoring
pipeline end to end with a scripted model.
"""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from agent.llm import StreamChunk
from evals import run_baseline
from evals.tasks import TASKS, tasks_by_tag, validate_suite


class _ScriptedLLM:
    """Fake model that writes hello.txt, then finishes."""

    def __init__(self, model: str | None = None) -> None:
        self.model = model or "scripted"
        self.calls = 0
        self.script = [
            {
                "content": "creating the file",
                "tool_calls": [
                    {
                        "id": "c1",
                        "name": "write_file",
                        "arguments": json.dumps(
                            {"path": "hello.txt", "content": "你好，Orion"}
                        ),
                    }
                ],
                "usage": {"completion_tokens": 5, "total_tokens": 15},
                "cost": 0.0,
            },
            {
                "content": "done",
                "tool_calls": [
                    {
                        "id": "c2",
                        "name": "finish_task",
                        "arguments": json.dumps({"summary": "created hello.txt"}),
                    }
                ],
                "usage": {"completion_tokens": 4, "total_tokens": 12},
                "cost": 0.0,
            },
        ]

    def _payload(self) -> dict:
        index = min(self.calls, len(self.script) - 1)
        self.calls += 1
        return self.script[index]

    def complete(self, messages, tools=None, *, memory=None, prepared=False):
        return self._payload()

    def stream_complete(self, messages, tools=None, *, memory=None, prepared=False):
        payload = self._payload()
        yield StreamChunk(text=payload["content"], done=True, final=payload)


class TestSuiteDefinition(unittest.TestCase):
    def test_suite_has_no_problems(self) -> None:
        self.assertEqual(validate_suite(), [])

    def test_task_ids_are_unique(self) -> None:
        ids = [task.id for task in TASKS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_task_has_a_checker_and_goal(self) -> None:
        for task in TASKS:
            self.assertTrue(task.goal.strip(), task.id)
            self.assertTrue(callable(task.check), task.id)
            self.assertGreater(task.max_steps, 0, task.id)

    def test_filter_by_tag(self) -> None:
        self.assertTrue(tasks_by_tag("file"))
        self.assertEqual(tasks_by_tag(None), TASKS)
        self.assertEqual(tasks_by_tag("no-such-tag"), ())

    def test_covers_core_capabilities(self) -> None:
        tags = {task.tag for task in TASKS}
        for expected in ("file", "code", "verify", "qa"):
            self.assertIn(expected, tags)


class TestHarness(unittest.TestCase):
    def test_dry_run_validates_without_a_model(self) -> None:
        self.assertEqual(run_baseline.main(["--dry-run"]), 0)

    def test_dry_run_rejects_unknown_selection(self) -> None:
        self.assertEqual(run_baseline.main(["--dry-run", "--task", "nope"]), 2)

    def test_scoring_pipeline_marks_a_completed_task_as_passed(self) -> None:
        task = next(task for task in TASKS if task.id == "create_file")
        with patch("agent.loop.LLMClient", _ScriptedLLM):
            outcome = run_baseline._run_one(task, model="scripted")

        self.assertTrue(outcome["ok"], outcome)
        self.assertEqual(outcome["id"], "create_file")
        self.assertGreaterEqual(outcome["steps"], 0)
        self.assertGreaterEqual(outcome["seconds"], 0.0)
        self.assertEqual(outcome["error"], "")

    def test_summary_aggregates_results(self) -> None:
        results = [
            {"id": "a", "tag": "t", "ok": True, "steps": 2, "tokens": 10, "seconds": 1.0},
            {"id": "b", "tag": "t", "ok": False, "steps": 3, "tokens": 20, "seconds": 2.0},
        ]
        summary = run_baseline._summarise(results, model="m")
        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["passed"], 1)
        self.assertEqual(summary["success_rate"], 0.5)
        self.assertEqual(summary["totals"]["steps"], 5)
        self.assertEqual(summary["totals"]["tokens"], 30)

    def test_run_one_restores_settings_and_leaves_the_config_alone(self) -> None:
        """A baseline run must not rewrite the caller's settings file.

        ``config.update_settings`` bootstraps to ``Path.cwd()``, so saving while
        the harness points at a temp workspace would leak that temp path into
        the real ``.agent/settings.json``. This pins that down.
        """
        import json
        from pathlib import Path as _Path

        from agent import config as config_mod
        from agent.settings_store import settings_path

        config_mod.reset_settings()
        before_settings = config_mod.get_settings()

        settings_file = settings_path(_Path.cwd())
        before_raw = settings_file.read_text(encoding="utf-8") if settings_file.is_file() else ""

        task = next(task for task in TASKS if task.id == "text_answer")
        with patch("agent.loop.LLMClient", _ScriptedLLM):
            run_baseline._run_one(task, model="scripted")

        # The process-level settings object is handed back untouched…
        self.assertIs(config_mod._settings, before_settings)
        # …and the on-disk settings file is byte-identical.
        if settings_file.is_file():
            self.assertEqual(settings_file.read_text(encoding="utf-8"), before_raw)


if __name__ == "__main__":
    unittest.main()
