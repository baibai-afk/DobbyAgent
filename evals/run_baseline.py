"""Run the capability baseline and record the numbers.

Usage::

    python -m evals.run_baseline                   # whole suite, configured model
    python -m evals.run_baseline --tag file        # only tasks with that tag
    python -m evals.run_baseline --task fix_bug    # a single task
    python -m evals.run_baseline --dry-run         # validate the suite, no model calls
    python -m evals.run_baseline --out custom.json

Every run writes ``evals/results/<timestamp>.json`` and prints a diff against the
previous run, so a regression is visible at a glance.

The suite needs a real model (it exercises the full agent loop). Use
``--dry-run`` in CI without credentials — it validates the suite definition and
the result format without spending tokens.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from evals.tasks import EvalTask, TASKS, tasks_by_tag, validate_suite

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _enable_utf8() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    except Exception:  # noqa: BLE001 - console encoding is best-effort
        pass


def _run_one(task: EvalTask, *, model: str | None) -> dict[str, Any]:
    """Execute one task in a throwaway workspace and score it.

    Isolation matters twice over here: the task must not touch the caller's
    workspace, *and* the harness must not rewrite the caller's settings file.
    ``config.update_settings`` bootstraps its state to ``Path.cwd()``, so a run
    that saved settings while pointed at the temp workspace would leak the
    throwaway path into the real config — it did exactly that once.
    """
    from unittest.mock import patch

    from agent import config as config_mod
    from agent.goal.integration import session_total_tokens
    from agent.loop import AgentLoop
    from agent.memory import TaskMemory
    from agent.registry_factory import build_agent_registry

    started = time.monotonic()
    error = ""
    steps = 0
    tokens = 0

    with tempfile.TemporaryDirectory(prefix=f"orion-eval-{task.id}-") as tmp:
        workspace = Path(tmp)
        if task.setup is not None:
            task.setup(workspace)

        previous_settings = config_mod._settings
        config_mod.reset_settings()
        config_mod._settings = config_mod.Settings().model_copy(
            update={"workspace_root": workspace}
        )
        memory = TaskMemory()
        try:
            # Hard block on settings writes for the duration of the run.
            with patch.object(config_mod, "save_stored_settings", lambda *a, **k: None):
                registry = build_agent_registry(memory)
                loop = AgentLoop(
                    model=model,
                    registry=registry,
                    max_steps=task.max_steps,
                    approval_callback=lambda *_: True,  # unattended run
                )
                try:
                    loop.run(task.goal, memory)
                except Exception as exc:  # noqa: BLE001 - a crash is a scored failure
                    error = f"{type(exc).__name__}: {exc}"
                elapsed = time.monotonic() - started

                try:
                    ok, detail = task.check(workspace, memory)
                except Exception as exc:  # noqa: BLE001
                    ok, detail = False, f"check raised: {exc}"

                steps = max(
                    (int(event.metadata.get("step", 0) or 0) for event in memory.events),
                    default=0,
                )
                tokens = session_total_tokens(memory)
        finally:
            config_mod._settings = previous_settings

    return {
        "id": task.id,
        "tag": task.tag,
        "ok": bool(ok) and not error,
        "detail": detail,
        "error": error,
        "steps": steps,
        "tokens": tokens,
        "seconds": round(elapsed, 2),
    }


def _summarise(results: list[dict[str, Any]], *, model: str | None) -> dict[str, Any]:
    passed = sum(1 for item in results if item["ok"])
    return {
        "model": model or "(configured default)",
        "recorded_at": time.time(),
        "total": len(results),
        "passed": passed,
        "success_rate": round(passed / len(results), 3) if results else 0.0,
        "totals": {
            "steps": sum(item["steps"] for item in results),
            "tokens": sum(item["tokens"] for item in results),
            "seconds": round(sum(item["seconds"] for item in results), 2),
        },
        "tasks": results,
    }


def _previous_result() -> dict[str, Any] | None:
    if not RESULTS_DIR.is_dir():
        return None
    files = sorted(RESULTS_DIR.glob("*.json"))
    if not files:
        return None
    try:
        return json.loads(files[-1].read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _print_diff(current: dict[str, Any], previous: dict[str, Any] | None) -> None:
    if previous is None:
        print("(no previous run to compare against)")
        return
    prev_tasks = {item["id"]: item for item in previous.get("tasks", [])}
    print(f"{'task':<16}{'now':>6}{'before':>9}   delta")
    for item in current["tasks"]:
        before = prev_tasks.get(item["id"])
        before_mark = "?" if before is None else ("PASS" if before["ok"] else "FAIL")
        now_mark = "PASS" if item["ok"] else "FAIL"
        flag = ""
        if before is not None:
            if item["ok"] and not before["ok"]:
                flag = "  <- fixed"
            elif not item["ok"] and before["ok"]:
                flag = "  <- REGRESSION"
        print(f"{item['id']:<16}{now_mark:>6}{before_mark:>9}{flag}")
    prev_rate = previous.get("success_rate")
    if prev_rate is not None:
        delta = current["success_rate"] - prev_rate
        print(
            f"\nsuccess rate: {previous['success_rate']:.0%} -> "
            f"{current['success_rate']:.0%} ({delta:+.0%})"
        )


def _select(tag: str | None, task_id: str | None) -> tuple[EvalTask, ...]:
    selected = tasks_by_tag(tag)
    if task_id:
        selected = tuple(task for task in selected if task.id == task_id)
    return selected


def main(argv: list[str] | None = None) -> int:
    _enable_utf8()
    parser = argparse.ArgumentParser(description="Run the Orion capability baseline.")
    parser.add_argument("--tag", help="only run tasks with this tag")
    parser.add_argument("--task", help="only run this task id")
    parser.add_argument("--model", help="model override (defaults to settings)")
    parser.add_argument("--dry-run", action="store_true", help="validate without calling a model")
    parser.add_argument("--out", help="explicit output path for the result JSON")
    args = parser.parse_args(argv)

    problems = validate_suite()
    if problems:
        for problem in problems:
            print(f"suite error: {problem}")
        return 2

    selected = _select(args.tag, args.task)
    if not selected:
        print("no tasks selected (check --tag / --task)")
        return 2

    if args.dry_run:
        print(f"suite ok: {len(TASKS)} tasks defined, {len(selected)} selected")
        print(f"tags: {', '.join(sorted({task.tag for task in TASKS}))}")
        for task in selected:
            print(f"  - {task.id:<14} [{task.tag}] {task.goal}")
        return 0

    previous = _previous_result()
    print(f"running {len(selected)} task(s)…\n")
    results: list[dict[str, Any]] = []
    for task in selected:
        outcome = _run_one(task, model=args.model)
        results.append(outcome)
        mark = "PASS" if outcome["ok"] else "FAIL"
        print(
            f"[{mark}] {task.id:<14} {outcome['seconds']:>6.1f}s "
            f"{outcome['steps']:>3} steps  {outcome['tokens']:>7} tok  {outcome['detail']}"
        )
        if outcome["error"]:
            print(f"        error: {outcome['error']}")

    summary = _summarise(results, model=args.model)
    print(
        f"\n{summary['passed']}/{summary['total']} passed "
        f"({summary['success_rate']:.0%})  "
        f"steps={summary['totals']['steps']}  "
        f"tokens={summary['totals']['tokens']}  "
        f"time={summary['totals']['seconds']}s"
    )
    print()
    _print_diff(summary, previous)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = Path(args.out) if args.out else RESULTS_DIR / f"{int(summary['recorded_at'])}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nresult saved: {out_path}")
    return 0 if summary["passed"] == summary["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
