from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any

from agent.config import get_settings
from agent.memory_system.proposals import create_proposal, list_proposals
from agent.reasoning.lessons import read_lessons
from agent.trace.store import list_runs

logger = logging.getLogger(__name__)

_last_activity = time.time()
_worker_lock = threading.Lock()
_worker_running = False


def touch_activity() -> None:
    global _last_activity
    _last_activity = time.time()


def seconds_idle() -> float:
    return time.time() - _last_activity


def maybe_run_idle_inference(*, force: bool = False) -> dict[str, Any] | None:
    settings = get_settings()
    if not settings.idle_inference_enabled and not force:
        return None
    if not force and seconds_idle() < settings.idle_inference_after_sec:
        return None

    global _worker_running
    with _worker_lock:
        if _worker_running:
            return None
        _worker_running = True

    try:
        return _run_idle_inference()
    finally:
        with _worker_lock:
            _worker_running = False


def _run_idle_inference() -> dict[str, Any]:
    settings = get_settings()
    lessons = read_lessons()
    runs = list_runs(limit=5)
    failed = [r for r in runs if r.get("status") in {"failed", "error", "interrupted"}]

    context_parts: list[str] = []
    if lessons:
        context_parts.append(f"Lessons:\n{lessons[:1500]}")
    for run in failed[:3]:
        context_parts.append(f"Failed run {run.get('run_id')}: {run.get('goal', '')[:200]}")

    if not context_parts:
        return {"proposals_created": 0, "reason": "no_context"}

    prompt = (
        "Based on the following agent history, suggest ONE concise optimization proposal.\n"
        "Respond with JSON only:\n"
        '{"title": "...", "rationale": "...", "steps": ["step1", "step2"], "confidence": 0.0-1.0}\n\n'
        + "\n\n".join(context_parts)
    )

    try:
        from agent.llm import LLMClient

        model = settings.idle_inference_model or settings.routing_fast_model
        llm = LLMClient(model=model)
        response = llm.complete([
            {"role": "system", "content": "You are a low-cost background planner. Be brief."},
            {"role": "user", "content": prompt},
        ])
        text = response.get("content", "").strip()
        proposal = _parse_proposal_json(text)
        if not proposal:
            return {"proposals_created": 0, "reason": "parse_failed"}

        existing = list_proposals(status="draft", limit=50)
        for item in existing:
            if item.get("title") == proposal["title"]:
                return {"proposals_created": 0, "reason": "duplicate"}

        pid = create_proposal(
            title=proposal["title"],
            rationale=proposal["rationale"],
            steps=proposal["steps"],
            source_run_ids=[r.get("run_id", "") for r in failed if r.get("run_id")],
            confidence=float(proposal.get("confidence", 0.5)),
        )
        return {"proposals_created": 1, "proposal_id": pid}
    except Exception as exc:  # noqa: BLE001 - logged
        logger.warning("Idle inference failed: %s", exc)
        return {"proposals_created": 0, "reason": str(exc)}


def _parse_proposal_json(text: str) -> dict[str, Any] | None:
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    title = str(data.get("title", "")).strip()
    rationale = str(data.get("rationale", "")).strip()
    steps = data.get("steps")
    if not title or not rationale or not isinstance(steps, list):
        return None
    return {
        "title": title,
        "rationale": rationale,
        "steps": [str(s) for s in steps[:8]],
        "confidence": float(data.get("confidence", 0.5)),
    }
