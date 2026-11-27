from __future__ import annotations

import json
import re
from typing import Any

from agent.output.formats import render_mermaid

OUTPUT_FORMATS = frozenset({"markdown", "json", "mindmap", "table", "auto"})
CONCRETE_OUTPUT_FORMATS = frozenset({"markdown", "json", "mindmap", "table"})


def normalize_output_format(fmt: str) -> str:
    normalized = (fmt or "markdown").strip().lower()
    if normalized not in CONCRETE_OUTPUT_FORMATS:
        return "markdown"
    return normalized


def detect_output_format(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        return "markdown"
    if _looks_like_json(stripped):
        return "json"
    if "|" in stripped and "---" in stripped:
        return "markdown"
    if _mostly_key_value(stripped):
        return "table"
    if _looks_like_mindmap(stripped):
        return "mindmap"
    return "markdown"


def resolve_output_format(fmt: str, text: str = "") -> str:
    normalized = (fmt or "markdown").strip().lower()
    if normalized == "auto":
        return detect_output_format(text)
    return normalize_output_format(normalized)


def format_final_answer(text: str, *, fmt: str, title: str = "") -> str:
    fmt = normalize_output_format(fmt)
    if fmt == "markdown":
        return text
    if fmt == "json":
        return _format_json(text)
    if fmt == "mindmap":
        return _format_mindmap(text, title=title)
    if fmt == "table":
        return _format_table(text)
    return text


def format_structured(data: dict[str, Any], *, fmt: str) -> str:
    fmt = normalize_output_format(fmt)
    if fmt == "json":
        return json.dumps(data, ensure_ascii=False, indent=2)
    if fmt == "markdown":
        lines = [f"## {data.get('title', 'Result')}", ""]
        for key, value in data.items():
            if key == "title":
                continue
            lines.append(f"- **{key}**: {value}")
        return "\n".join(lines)
    if fmt == "table":
        rows = [{"key": k, "value": str(v)} for k, v in data.items()]
        return _rows_to_markdown_table(rows, headers=["key", "value"])
    if fmt == "mindmap":
        root = str(data.get("title", "Result"))
        body = "\n".join(f"  {k}: {v}" for k, v in data.items() if k != "title")
        return format_final_answer(body or str(data), fmt="mindmap", title=root)
    return str(data)


def output_format_prompt_hint(fmt: str, *, strict: bool = False) -> str:
    normalized = (fmt or "markdown").strip().lower()
    if normalized in {"", "markdown"}:
        hint = (
            "\nFinal answer format: markdown. Lead with the result or decision, then supporting "
            "detail. Keep it scannable — short paragraphs, bullets when listing, fenced code blocks "
            "for code. Do not restate the question or paste raw tool output.\n"
        )
        if strict:
            hint += "Keep the reply tight; no extra commentary beyond what was asked.\n"
        return hint
    if normalized == "auto":
        return (
            "\nFinal answer format: respond naturally; output will be auto-detected "
            "(JSON, table, mindmap, or markdown).\n"
        )
    fmt = normalize_output_format(normalized)
    base = f"\nFinal answer format: respond with {fmt.upper()} when calling finish_task / FINAL_ANSWER."
    if fmt == "json":
        base += " Prefer valid JSON object or array."
    elif fmt == "mindmap":
        base += " Structure content as hierarchical bullet points (root → branches)."
    elif fmt == "table":
        base += " Use markdown table or key: value lines."
    if strict:
        base += " Do not wrap in extra commentary outside the requested format."
    return base + "\n"


def _format_json(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    try:
        parsed = json.loads(stripped)
        return json.dumps(parsed, ensure_ascii=False, indent=2)
    except json.JSONDecodeError:
        return json.dumps({"answer": text.strip(), "format": "json"}, ensure_ascii=False, indent=2)


def _format_mindmap(text: str, *, title: str = "") -> str:
    root = title.strip() or _first_line(text) or "Summary"
    lines = _bullet_lines(text)
    mermaid_lines = ["mindmap", f"  root(({_escape_mermaid(root)}))"]
    for line in lines[:20]:
        indent = line.count("\t") + (len(line) - len(line.lstrip(" "))) // 2
        content = line.lstrip("-* \t").strip()
        if not content:
            continue
        prefix = "  " + "  " * min(indent + 1, 4)
        mermaid_lines.append(f"{prefix}{_escape_mermaid(content)}")
    mermaid = "\n".join(mermaid_lines)
    path = render_mermaid(title=root, mermaid=mermaid)
    return f"{text.strip()}\n\n---\nMermaid mindmap saved: {path}\n\n```mermaid\n{mermaid}\n```"


def _format_table(text: str) -> str:
    if "|" in text and "---" in text:
        return text
    rows: list[dict[str, str]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if ":" in line and "|" not in line:
            key, _, value = line.partition(":")
            rows.append({"key": key.strip(), "value": value.strip()})
        elif line.startswith(("-", "*")):
            rows.append({"item": line.lstrip("-* ").strip()})
    if not rows:
        return text
    headers = list(rows[0].keys())
    return _rows_to_markdown_table(rows, headers=headers)


def _rows_to_markdown_table(rows: list[dict[str, str]], *, headers: list[str]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(row.get(h, "")) for h in headers) + " |")
    return "\n".join(lines)


def _first_line(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line[:80]
    return ""


def _bullet_lines(text: str) -> list[str]:
    lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(("-", "*", "•")) or re.match(r"^\d+\.", stripped):
            lines.append(line.rstrip())
        elif stripped and not lines:
            lines.append(f"- {stripped}")
    if not lines:
        for chunk in re.split(r"[;\n]+", text):
            chunk = chunk.strip()
            if chunk:
                lines.append(f"- {chunk[:120]}")
    return lines


def _escape_mermaid(text: str) -> str:
    return text.replace('"', "'").replace("(", "").replace(")", "")[:100]


def _looks_like_json(text: str) -> bool:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    if not stripped.startswith(("{", "[")):
        return False
    try:
        json.loads(stripped)
        return True
    except json.JSONDecodeError:
        return False


def _mostly_key_value(text: str) -> bool:
    matches = 0
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "-", "*", "|")):
            continue
        if re.match(r"^[\w][\w\s]*:\s+\S", line):
            matches += 1
    return matches >= 3


def _looks_like_mindmap(text: str) -> bool:
    bullets = _bullet_lines(text)
    if len(bullets) < 2:
        return False
    for line in bullets:
        if line.startswith((" ", "\t")):
            return True
        stripped = line.lstrip()
        indent = len(line) - len(stripped)
        if indent >= 2 and stripped.startswith(("-", "*", "•")):
            return True
    return False
