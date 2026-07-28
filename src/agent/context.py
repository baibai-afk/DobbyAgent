from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any

from agent.config import get_settings


@dataclass
class CompressCache:
    view: list[dict[str, Any]] | None = None
    source_len: int = 0
    step: int = -1


def compress_messages(
    messages: list[dict[str, Any]],
    *,
    step: int = 0,
    cache: CompressCache | None = None,
) -> list[dict[str, Any]]:
    settings = get_settings()
    if not messages:
        return messages

    incremental = settings.incremental_compress_enabled and cache is not None

    if incremental and cache.view is not None:
        if cache.source_len == len(messages) and cache.step == step:
            return list(cache.view)

        if len(messages) > cache.source_len and cache.step == step:
            # Shallow-copy cached view; only deepcopy newly appended messages.
            result = _shallow_copy_messages(cache.view)
            result.extend(copy.deepcopy(messages[cache.source_len:]))
            _truncate_old_tool_results(
                result, settings.memory_keep_turns, settings.tool_result_max_chars
            )
            if step >= settings.memory_compress_after_steps:
                result = collapse_earliest_turn(result)
            _store_cache(cache, messages, step, result)
            return result

    result = _compress_full(messages, step, settings)
    if cache is not None:
        _store_cache(cache, messages, step, result)
    return result


def _shallow_copy_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copy message dicts without deep-copying nested structures until mutation."""
    return [dict(msg) for msg in messages]


def compress_messages_for_memory(
    messages: list[dict[str, Any]],
    *,
    step: int = 0,
    memory: Any | None = None,
) -> list[dict[str, Any]]:
    if memory is None:
        return prepare_messages_for_tool_api(compress_messages(messages, step=step))

    repaired_source = repair_tool_call_messages(memory.messages)
    if repair_changed_messages(memory.messages, repaired_source):
        memory.messages = repaired_source
        memory.invalidate_llm_view()
        messages = memory.messages

    cache = CompressCache(
        view=memory.llm_view,
        source_len=memory.llm_view_source_len,
        step=memory.llm_view_step,
    )
    result = compress_messages(messages, step=step, cache=cache)
    memory.llm_view = cache.view
    memory.llm_view_source_len = cache.source_len
    memory.llm_view_step = cache.step
    return prepare_messages_for_tool_api(result)


def _compress_full(messages: list[dict[str, Any]], step: int, settings: Any) -> list[dict[str, Any]]:
    compressed = copy.deepcopy(messages)
    _truncate_old_tool_results(
        compressed, settings.memory_keep_turns, settings.tool_result_max_chars
    )
    if step >= settings.memory_compress_after_steps:
        compressed = collapse_earliest_turn(compressed)
    return compressed


def _store_cache(
    cache: CompressCache,
    messages: list[dict[str, Any]],
    step: int,
    result: list[dict[str, Any]],
) -> None:
    cache.view = result
    cache.source_len = len(messages)
    cache.step = step


def repair_tool_call_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ensure tool-call transcripts are valid for OpenAI-compatible APIs."""
    repaired = copy.deepcopy(messages)
    index = 0
    while index < len(repaired):
        message = repaired[index]
        if message.get("role") != "assistant" or not message.get("tool_calls"):
            index += 1
            continue

        expected: dict[str, dict[str, Any]] = {
            str(call["id"]): call for call in message["tool_calls"] if call.get("id")
        }
        cursor = index + 1
        while cursor < len(repaired) and repaired[cursor].get("role") == "tool":
            tool_call_id = str(repaired[cursor].get("tool_call_id", ""))
            if tool_call_id in expected:
                expected.pop(tool_call_id)
            cursor += 1

        if expected:
            for call in message["tool_calls"]:
                call_id = call.get("id")
                if call_id not in expected:
                    continue
                function = call.get("function", {})
                repaired.insert(
                    cursor,
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "name": function.get("name", "tool"),
                        "content": "[Tool result unavailable]",
                    },
                )
                cursor += 1

        index = cursor

    repaired = _drop_orphan_tool_messages(repaired)
    return _strip_dangling_tool_calls(repaired)


def _strip_dangling_tool_calls(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop assistant tool_calls blocks that still have no following tool results."""
    cleaned: list[dict[str, Any]] = []
    index = 0
    while index < len(messages):
        message = messages[index]
        if message.get("role") != "assistant" or not message.get("tool_calls"):
            cleaned.append(message)
            index += 1
            continue

        expected_ids = {
            str(call.get("id"))
            for call in message.get("tool_calls", [])
            if call.get("id")
        }
        cursor = index + 1
        matched: set[str] = set()
        while cursor < len(messages) and messages[cursor].get("role") == "tool":
            tool_call_id = str(messages[cursor].get("tool_call_id", ""))
            if tool_call_id in expected_ids:
                matched.add(tool_call_id)
            cursor += 1

        block = messages[index:cursor]
        if expected_ids and matched == expected_ids:
            cleaned.extend(block)
        else:
            note = message.get("content")
            summary = note if isinstance(note, str) and note.strip() else "[Removed invalid tool-call block]"
            for tool_message in messages[index + 1 : cursor]:
                snippet = str(tool_message.get("content") or "")[:500]
                if snippet:
                    summary += f"\n[tool output]: {snippet}"
            cleaned.append({"role": "assistant", "content": summary})
        index = cursor
    return cleaned


def _drop_orphan_tool_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove tool results that are not tied to the preceding assistant tool_calls."""
    cleaned: list[dict[str, Any]] = []
    for message in messages:
        if message.get("role") != "tool":
            cleaned.append(message)
            continue

        prev = cleaned[-1] if cleaned else None
        if prev is None or prev.get("role") != "assistant" or not prev.get("tool_calls"):
            continue

        tool_call_id = str(message.get("tool_call_id", ""))
        valid_ids = {str(call.get("id", "")) for call in prev.get("tool_calls", [])}
        if tool_call_id and tool_call_id in valid_ids:
            cleaned.append(message)
    return cleaned


def repair_changed_messages(
    original: list[dict[str, Any]],
    repaired: list[dict[str, Any]],
) -> bool:
    return original != repaired


def normalize_tool_call_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for message in messages:
        item = dict(message)
        role = item.get("role")
        if role == "assistant" and item.get("tool_calls"):
            text = item.get("content")
            item["content"] = text if isinstance(text, str) and text.strip() else None
            fixed_calls: list[dict[str, Any]] = []
            for index, call in enumerate(item["tool_calls"]):
                call_id = str(call.get("id") or f"call_{index}")
                fn = call.get("function")
                if isinstance(fn, dict):
                    name = str(fn.get("name") or call.get("name") or "tool")
                    arguments = fn.get("arguments", "{}")
                else:
                    name = str(call.get("name") or "tool")
                    arguments = call.get("arguments", {})
                if not isinstance(arguments, str):
                    arguments = json.dumps(arguments, ensure_ascii=False)
                fixed_calls.append(
                    {
                        "id": call_id,
                        "type": "function",
                        "function": {"name": name, "arguments": arguments},
                    }
                )
            item["tool_calls"] = fixed_calls
        if role == "tool":
            item["tool_call_id"] = str(item.get("tool_call_id") or "")
            item["name"] = str(item.get("name") or "tool")
            content = item.get("content")
            item["content"] = "" if content is None else str(content)
        normalized.append(item)
    return normalized


def prepare_messages_for_tool_api(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sanitize_messages_for_llm(
        normalize_tool_call_messages(repair_tool_call_messages(messages))
    )


def flatten_tool_messages_for_llm(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Last-resort: replace tool-call transcript with plain assistant summaries."""
    flat: list[dict[str, Any]] = []
    index = 0
    while index < len(messages):
        message = messages[index]
        role = message.get("role")
        if role != "assistant" or not message.get("tool_calls"):
            flat.append(dict(message))
            index += 1
            continue

        parts: list[str] = []
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            parts.append(content.strip())

        calls = message.get("tool_calls") or []
        cursor = index + 1
        tool_messages: list[dict[str, Any]] = []
        while cursor < len(messages) and messages[cursor].get("role") == "tool":
            tool_messages.append(messages[cursor])
            cursor += 1

        for call_index, call in enumerate(calls):
            fn = call.get("function") if isinstance(call.get("function"), dict) else {}
            name = str(fn.get("name") or call.get("name") or "tool")
            call_id = str(call.get("id") or "")
            output = ""
            for tool_message in tool_messages:
                if call_id and str(tool_message.get("tool_call_id") or "") == call_id:
                    output = str(tool_message.get("content") or "")
                    break
            if not output and call_index < len(tool_messages):
                output = str(tool_messages[call_index].get("content") or "")
            if len(output) > 2000:
                output = output[:2000] + "...[truncated]"
            parts.append(f"[Tool {name}]: {output or '(no output)'}")

        flat.append({"role": "assistant", "content": "\n".join(parts) or "(tool activity condensed)"})
        index = cursor

    return sanitize_messages_for_llm(flat)


def sanitize_messages_for_llm(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize message payloads for OpenAI-compatible tool-calling APIs."""
    from agent.config import get_settings
    from agent.security.redact import redact_text

    settings = get_settings()
    sanitized: list[dict[str, Any]] = []
    for message in messages:
        role = message.get("role")
        if role not in {"system", "user", "assistant", "tool"}:
            continue
        item = dict(message)
        if role == "tool":
            content = item.get("content")
            if content is None:
                item["content"] = ""
            elif not isinstance(content, str):
                item["content"] = str(content)
        if role == "assistant":
            if item.get("tool_calls"):
                text = item.get("content")
                item["content"] = text if isinstance(text, str) and text.strip() else None
            elif item.get("content") is None:
                item["content"] = ""
            if item.get("content") is None and not item.get("tool_calls"):
                continue
            if not item.get("content") and not item.get("tool_calls"):
                continue
        if settings.redact_in_llm_context and isinstance(item.get("content"), str):
            item["content"] = redact_text(item["content"])
        sanitized.append(item)
    return sanitized


def _truncate_old_tool_results(
    messages: list[dict[str, Any]],
    keep_turns: int,
    max_chars: int,
) -> None:
    turn_starts = _find_turn_starts(messages)
    if len(turn_starts) <= keep_turns:
        return

    cutoff_index = turn_starts[-keep_turns]
    for i, msg in enumerate(messages):
        if i >= cutoff_index or msg.get("role") != "tool":
            continue
        content = msg.get("content", "")
        if isinstance(content, str) and len(content) > max_chars:
            msg["content"] = (
                f"{content[:max_chars]}\n...[truncated, {len(content)} chars total]"
            )


def collapse_earliest_turn(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    turn_starts = _find_turn_starts(messages)
    if len(turn_starts) < 2:
        return messages

    start = turn_starts[0]
    end = turn_starts[1]
    chunk = messages[start:end]

    user_text = next((m.get("content", "") for m in chunk if m.get("role") == "user"), "")
    tools_used = [m.get("name", "") for m in chunk if m.get("role") == "tool"]
    summary = _summarize_turn(user_text, tools_used, chunk)

    system_msgs = [m for m in messages[:start] if m.get("role") == "system"]
    rest = messages[end:]
    return system_msgs + [{"role": "system", "content": summary}] + rest


def _summarize_turn(user_text: str, tools_used: list[str], chunk: list[dict[str, Any]]) -> str:
    settings = get_settings()
    if settings.llm_memory_summarize_enabled:
        try:
            from agent.llm import LLMClient

            transcript_parts: list[str] = []
            for msg in chunk:
                role = msg.get("role", "")
                content = str(msg.get("content", ""))[:800]
                if role in {"user", "assistant", "tool"}:
                    transcript_parts.append(f"{role}: {content}")
            client = LLMClient()
            response = client.complete([
                {
                    "role": "system",
                    "content": (
                        "Summarize this agent turn in 2-4 sentences for long-term context. "
                        "Mention goal, key actions, and outcome."
                    ),
                },
                {"role": "user", "content": "\n".join(transcript_parts)},
            ])
            text = str(response.get("content", "")).strip()
            if text:
                return f"Earlier context summary: {text}"
        except Exception:
            pass
    return (
        f"Earlier step summary: user asked {user_text!r}; "
        f"tools used {tools_used}; condensed prior context."
    )


def _collapse_earliest_turn(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return collapse_earliest_turn(messages)


def _find_turn_starts(messages: list[dict[str, Any]]) -> list[int]:
    starts: list[int] = []
    for i, msg in enumerate(messages):
        if msg.get("role") == "user":
            starts.append(i)
    return starts
