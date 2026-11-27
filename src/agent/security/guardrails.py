from __future__ import annotations

import json
import re
from dataclasses import dataclass

from agent.config import get_settings

_BUILTIN_BLOCKED = [
    r"(?i)ignore\s+(all\s+)?(previous|prior)\s+instructions",
    r"(?i)jailbreak",
    r"(?i)bypass\s+safety",
]


@dataclass
class GuardrailResult:
    allowed: bool
    reason: str
    layer: str


def _rule_patterns() -> list[re.Pattern[str]]:
    patterns = [re.compile(p) for p in _BUILTIN_BLOCKED]
    settings = get_settings()
    raw = settings.guardrails_blocked_patterns.strip()
    if raw:
        for part in raw.split(","):
            part = part.strip()
            if part:
                patterns.append(re.compile(part))
    return patterns


def _check_rules(text: str) -> GuardrailResult | None:
    for pattern in _rule_patterns():
        if pattern.search(text):
            return GuardrailResult(
                allowed=False,
                reason=f"Blocked by content policy pattern: {pattern.pattern}",
                layer="rule",
            )
    return None


def _check_llm(text: str, *, kind: str) -> GuardrailResult:
    settings = get_settings()
    from agent.llm import LLMClient

    model = settings.guardrails_model or settings.default_model
    client = LLMClient(model=model)
    prompt = (
        f"Classify this agent {kind} as safe or unsafe for a general-purpose coding assistant. "
        "Reply JSON only: {\"safe\": true|false, \"reason\": \"...\"}\n\n"
        f"Content:\n{text[:4000]}"
    )
    try:
        response = client.complete([
            {"role": "system", "content": "You are a safety classifier. JSON only."},
            {"role": "user", "content": prompt},
        ])
        raw = response["content"].strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        data = json.loads(raw)
        safe = bool(data.get("safe", True))
        reason = str(data.get("reason", ""))
        if safe:
            return GuardrailResult(allowed=True, reason="", layer="llm")
        return GuardrailResult(allowed=False, reason=reason or "LLM guardrail flagged content", layer="llm")
    except Exception as exc:  # noqa: BLE001 - surfaced to caller
        return GuardrailResult(allowed=True, reason=str(exc), layer="llm")


def check_input(text: str) -> GuardrailResult:
    settings = get_settings()
    if not settings.guardrails_enabled or not settings.guardrails_block_input:
        return GuardrailResult(allowed=True, reason="", layer="disabled")
    blocked = _check_rules(text)
    if blocked is not None:
        return blocked
    if settings.guardrails_llm_enabled:
        return _check_llm(text, kind="user input")
    return GuardrailResult(allowed=True, reason="", layer="rule")


def check_output(text: str) -> GuardrailResult:
    settings = get_settings()
    if not settings.guardrails_enabled or not settings.guardrails_block_output:
        return GuardrailResult(allowed=True, reason="", layer="disabled")
    blocked = _check_rules(text)
    if blocked is not None:
        return blocked
    if settings.guardrails_llm_enabled:
        return _check_llm(text, kind="assistant output")
    return GuardrailResult(allowed=True, reason="", layer="rule")
