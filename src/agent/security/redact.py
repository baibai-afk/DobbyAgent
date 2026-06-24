from __future__ import annotations

import re
from typing import Pattern

from agent.config import get_settings
from agent.tools.base import ToolResult

_DEFAULT_PATTERNS: list[tuple[str, Pattern[str]]] = [
    (
        "api_key",
        re.compile(r"\b(sk-[A-Za-z0-9]{8,}|sk-ant-[A-Za-z0-9\-]{8,})\b"),
    ),
    (
        "bearer",
        re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
    ),
    (
        "env_secret",
        re.compile(
            r"(?i)(api_key|secret|password|token|passwd)\s*=\s*[^\s#]+"
        ),
    ),
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    ),
    (
        "phone_cn",
        re.compile(r"\b1[3-9]\d{9}\b"),
    ),
    (
        "credit_card",
        re.compile(r"\b(?:\d[ -]*?){13,16}\b"),
    ),
]


def _mask_match(match: re.Match[str]) -> str:
    value = match.group(0)
    if len(value) <= 8:
        return "****"
    return f"{value[:4]}****{value[-4:]}"


def _compiled_extra() -> list[Pattern[str]]:
    settings = get_settings()
    raw = settings.redact_extra_patterns.strip()
    if not raw:
        return []
    patterns: list[Pattern[str]] = []
    for part in raw.split(","):
        part = part.strip()
        if part:
            patterns.append(re.compile(part))
    return patterns


def redact_text(text: str, *, extra_patterns: list[str] | None = None) -> str:
    settings = get_settings()
    if not settings.redact_enabled or not text:
        return text
    result = text
    for _, pattern in _DEFAULT_PATTERNS:
        result = pattern.sub(_mask_match, result)
    for pattern in _compiled_extra():
        result = pattern.sub(_mask_match, result)
    if extra_patterns:
        for raw in extra_patterns:
            if raw.strip():
                result = re.compile(raw.strip()).sub(_mask_match, result)
    return result


def redact_tool_result(result: ToolResult) -> ToolResult:
    if not get_settings().redact_enabled:
        return result
    return ToolResult(
        success=result.success,
        output=redact_text(result.output),
        metadata=result.metadata,
    )
