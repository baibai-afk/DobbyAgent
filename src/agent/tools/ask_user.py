from __future__ import annotations

import json
import re
from typing import Any, Callable

from agent.tools.base import Tool, ToolResult

_ask_user_handler: Callable[[str], str] | None = None

MAX_QUESTIONS = 5
MAX_OPTIONS = 8

_QUESTION_TEXT_RE = re.compile(r'"question"\s*:\s*"((?:[^"\\]|\\.)*)')


def set_ask_user_handler(handler: Callable[[str], str] | None) -> None:
    global _ask_user_handler
    _ask_user_handler = handler


def _maybe_json(value: Any) -> Any:
    """Decode a JSON-encoded string payload (models sometimes stringify arguments)."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text or text[0] not in "[{":
        return value
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return value


def _coerce_options(raw: Any) -> list[str]:
    raw = _maybe_json(raw)
    if not isinstance(raw, list):
        return []
    options: list[str] = []
    seen: set[str] = set()
    for entry in raw:
        if isinstance(entry, dict):
            text = (
                entry.get("label")
                or entry.get("value")
                or entry.get("text")
                or entry.get("title")
                or ""
            )
        else:
            text = entry
        text = str(text or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        options.append(text)
        if len(options) >= MAX_OPTIONS:
            break
    return options


def _coerce_question_entry(entry: Any) -> tuple[str, list[str]] | None:
    entry = _maybe_json(entry)
    if isinstance(entry, str):
        text = entry.strip()
        return (text, []) if text else None
    if not isinstance(entry, dict):
        return None
    text = str(
        entry.get("question") or entry.get("text") or entry.get("prompt") or ""
    ).strip()
    if not text:
        return None
    return text, _coerce_options(entry.get("options"))


def _recover_from_raw_text(raw: str) -> list[dict[str, Any]]:
    """Extract question text from malformed/truncated JSON arguments."""
    found = _QUESTION_TEXT_RE.findall(raw)
    items: list[dict[str, Any]] = []
    for chunk in found:
        try:
            text = json.loads(f'"{chunk}"')
        except json.JSONDecodeError:
            text = chunk
        text = str(text).strip()
        if text:
            items.append({"question": text})
        if len(items) >= MAX_QUESTIONS:
            break
    return items


def normalize_ask_user_questions(arguments: Any) -> list[dict[str, Any]]:
    """Best-effort extraction of ``[{question, options}]`` from ask_user arguments.

    Tolerates the shapes models actually emit: a single ``question``, a ``questions``
    array of dicts *or* plain strings, ``questions`` as a JSON string, option objects
    instead of strings, and arguments wrapped in ``raw`` when JSON parsing failed.
    """
    arguments = _maybe_json(arguments)
    if not isinstance(arguments, dict):
        return []

    entries: list[Any] = []
    raw_questions = _maybe_json(arguments.get("questions"))
    if isinstance(raw_questions, list):
        entries = raw_questions
    elif isinstance(raw_questions, str) and raw_questions.strip():
        entries = [raw_questions]
    elif isinstance(raw_questions, dict):
        entries = [raw_questions]

    if not entries and str(arguments.get("question") or "").strip():
        entries = [{"question": arguments.get("question"), "options": arguments.get("options")}]

    if not entries:
        for key in ("raw", "input", "arguments", "payload"):
            nested = _maybe_json(arguments.get(key))
            if isinstance(nested, dict):
                recovered = normalize_ask_user_questions(nested)
                if recovered:
                    return recovered
            elif isinstance(nested, str) and nested.strip():
                recovered = _recover_from_raw_text(nested)
                if recovered:
                    return recovered
        return []

    items: list[dict[str, Any]] = []
    for entry in entries:
        coerced = _coerce_question_entry(entry)
        if coerced is None:
            continue
        text, options = coerced
        items.append({"question": text, "options": options} if options else {"question": text})
        if len(items) >= MAX_QUESTIONS:
            break

    if not items:
        for key in ("raw", "input", "arguments", "payload"):
            nested = _maybe_json(arguments.get(key))
            if isinstance(nested, str) and nested.strip():
                recovered = _recover_from_raw_text(nested)
                if recovered:
                    return recovered
    return items


def normalize_ask_user_arguments(arguments: Any) -> dict[str, Any]:
    """Canonicalise ask_user arguments so every consumer sees ``questions[]``."""
    questions = normalize_ask_user_questions(arguments)
    if not questions:
        return {}
    return {"questions": questions}


def summarize_ask_user_arguments(arguments: dict[str, Any]) -> str:
    """Human-readable summary for events and legacy single-question callbacks."""
    questions = normalize_ask_user_questions(arguments)
    if not questions:
        return ""
    if len(questions) == 1:
        return str(questions[0]["question"])
    return "\n".join(
        f"{index}. {item['question']}" for index, item in enumerate(questions, start=1)
    )


class AskUserTool(Tool):
    name = "ask_user"
    description = (
        "Ask the user clarifying question(s) when you need more information. "
        "Prefer 2–5 short options per question when choices are known; the UI always offers "
        "「Other」 for free text. Use questions[] for multiple clarifications in one call."
    )

    def parameters_schema(self) -> dict[str, Any]:
        option_items = {"type": "string"}
        return {
            "type": "object",
            "properties": {
                "question": {
                    "type": "string",
                    "description": "Single question (use when asking one thing)",
                },
                "options": {
                    "type": "array",
                    "items": option_items,
                    "maxItems": 8,
                    "description": "Suggested answers for question (optional)",
                },
                "questions": {
                    "type": "array",
                    "maxItems": 5,
                    "items": {
                        "type": "object",
                        "properties": {
                            "question": {"type": "string"},
                            "options": {
                                "type": "array",
                                "items": option_items,
                                "maxItems": 8,
                            },
                        },
                        "required": ["question"],
                    },
                    "description": "Multiple questions, each with optional options",
                },
            },
            "anyOf": [{"required": ["question"]}, {"required": ["questions"]}],
        }

    def run(self, question: str = "", **kwargs: Any) -> ToolResult:
        prompt = summarize_ask_user_arguments({"question": question, **kwargs})
        if not prompt:
            return ToolResult(success=False, output="ask_user requires question or questions.")
        if _ask_user_handler is None:
            return ToolResult(
                success=False,
                output="No user interaction handler configured.",
                pending=True,
            )
        answer = _ask_user_handler(prompt)
        return ToolResult(success=True, output=answer)
