from __future__ import annotations

import json
import re
from typing import Any

_HANDOFF_KEYS = (
    "status",
    "summary",
    "files_changed",
    "commands_run",
    "artifacts",
    "blockers",
    "verify_suggestions",
)


def parse_handoff(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if not text:
        return {"status": "unknown", "summary": ""}

    parsed = _try_parse_json(text)
    if parsed is not None:
        return _normalize_handoff(parsed, fallback_summary=text)

    return {
        "status": "done" if text else "unknown",
        "summary": text,
        "files_changed": [],
        "commands_run": [],
        "artifacts": [],
        "blockers": [],
        "verify_suggestions": [],
    }


def _try_parse_json(text: str) -> dict[str, Any] | None:
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    if not isinstance(data, dict):
        return None
    return data


def _normalize_handoff(data: dict[str, Any], *, fallback_summary: str) -> dict[str, Any]:
    summary = str(data.get("summary") or fallback_summary).strip()
    status = str(data.get("status") or ("done" if summary else "unknown")).strip()
    result: dict[str, Any] = {
        "status": status,
        "summary": summary,
    }
    for key in _HANDOFF_KEYS:
        if key in ("status", "summary"):
            continue
        value = data.get(key, [])
        if isinstance(value, list):
            result[key] = [str(item) for item in value if str(item).strip()]
        else:
            result[key] = []
    return result


def format_handoff_json(handoff: dict[str, Any]) -> str:
    return json.dumps(handoff, ensure_ascii=False, indent=2)
