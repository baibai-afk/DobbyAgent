from __future__ import annotations
import logging


import copy
import json
from dataclasses import dataclass
from typing import Any

from agent.config import get_settings

logger = logging.getLogger(__name__)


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
    llm: Any = None,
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
                result = collapse_earliest_turn(result, llm=llm)
            _store_cache(cache, messages, step, result)
            return result

    result = _compress_full(messages, step, settings, llm)
    if cache is not None:
        _store_cache(cache, messages, step, result)
    return result


def _shallow_copy_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copy message dicts without deep-copying nested structures until mutation."""
    return [dict(msg) for msg in messages]


def _int_setting(settings: Any, name: str, default: int) -> int:
    """Read an int setting, tolerating mocked settings objects in tests."""
    value = getattr(settings, name, default)
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return value


def compress_messages_for_memory(
    messages: list[dict[str, Any]],
    *,
    step: int = 0,
    memory: Any | None = None,
    llm: Any = None,
) -> list[dict[str, Any]]:
    settings = get_settings()
    budget = {
        "max_chars": _int_setting(settings, "context_max_chars", 0),
        "keep_recent": _int_setting(settings, "context_keep_recent_messages", 40),
    }

    if memory is None:
        compressed = compress_messages(messages, step=step, llm=llm)
        return prepare_messages_for_tool_api(enforce_context_budget(compressed, **budget))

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
    result = compress_messages(messages, step=step, cache=cache, llm=llm)
    memory.llm_view = cache.view
    memory.llm_view_source_len = cache.source_len
    memory.llm_view_step = cache.step
    return prepare_messages_for_tool_api(enforce_context_budget(result, **budget))


def _compress_full(
    messages: list[dict[str, Any]], step: int, settings: Any, llm: Any = None
) -> list[dict[str, Any]]:
    compressed = copy.deepcopy(messages)
    _truncate_old_tool_results(
        compressed, settings.memory_keep_turns, settings.tool_result_max_chars
    )
    if step >= settings.memory_compress_after_steps:
        compressed = collapse_earliest_turn(compressed, llm=llm)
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
    """Remove tool results that are not tied to the preceding assistant tool_calls block.

    Must track the whole tool_calls block instead of only the immediately preceding
    message: a single assistant turn can legitimately produce several parallel tool
    calls, i.e. several consecutive ``role="tool"`` messages. Looking only at
    ``cleaned[-1]`` dropped every result after the first one, which then made
    ``_strip_dangling_tool_calls`` discard the entire (valid) block.
    """
    cleaned: list[dict[str, Any]] = []
    pending_ids: set[str] = set()
    for message in messages:
        role = message.get("role")
        if role == "assistant":
            pending_ids = {
                str(call.get("id"))
                for call in (message.get("tool_calls") or [])
                if call.get("id")
            }
            cleaned.append(message)
            continue
        if role != "tool":
            pending_ids = set()
            cleaned.append(message)
            continue

        tool_call_id = str(message.get("tool_call_id", ""))
        if tool_call_id and tool_call_id in pending_ids:
            cleaned.append(message)
            pending_ids.discard(tool_call_id)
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
                from agent.context import summarize_tool_output

                output = summarize_tool_output(output, 2000)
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


def summarize_tool_output(content: str, max_chars: int) -> str:
    """Compress large tool output while preserving head, tail, and error hints."""
    if len(content) <= max_chars:
        return content

    lines = content.splitlines()
    total_lines = len(lines)
    total_chars = len(content)

    error_markers = ("error", "failed", "exception", "traceback", "fatal", "失败", "错误", "异常")
    important: list[str] = []
    for line in lines:
        lower = line.lower()
        if any(marker in lower for marker in error_markers):
            snippet = line.strip()
            if snippet and snippet not in important:
                important.append(snippet)
        if len(important) >= 8:
            break

    head_budget = int(max_chars * 0.45)
    tail_budget = int(max_chars * 0.35)
    meta_budget = max_chars - head_budget - tail_budget

    head = content[:head_budget].rstrip()
    tail = content[-tail_budget:].lstrip()

    meta_parts = [
        f"[summarized tool output: {total_chars} chars, {total_lines} lines]",
    ]
    if important:
        meta_parts.append("Key lines:")
        for line in important[:6]:
            if len(line) > 180:
                line = line[:177] + "..."
            meta_parts.append(f"- {line}")
    meta = "\n".join(meta_parts)[:meta_budget]

    return f"{head}\n...{meta}...\n{tail}"


def _message_chars(message: dict[str, Any]) -> int:
    """Approximate the bytes this message adds to the request payload."""
    content = message.get("content")
    if isinstance(content, str):
        total = len(content)
    elif content is None:
        total = 0
    else:
        total = len(json.dumps(content, ensure_ascii=False))
    tool_calls = message.get("tool_calls")
    if tool_calls:
        total += len(json.dumps(tool_calls, ensure_ascii=False))
    return total


def _total_chars(messages: list[dict[str, Any]]) -> int:
    return sum(_message_chars(message) for message in messages)


def _split_atomic_blocks(messages: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Group messages into blocks that are safe to drop together.

    An assistant message carrying tool_calls plus the tool results answering it
    form one block: dropping only half of it leaves the transcript invalid (the
    API then rejects the whole request) or loses the pairing on the next repair.
    """
    blocks: list[list[dict[str, Any]]] = []
    index = 0
    total = len(messages)
    while index < total:
        message = messages[index]
        if message.get("role") == "assistant" and message.get("tool_calls"):
            pending = {
                str(call.get("id"))
                for call in message.get("tool_calls") or []
                if call.get("id")
            }
            block = [message]
            index += 1
            while index < total and messages[index].get("role") == "tool":
                tool_call_id = str(messages[index].get("tool_call_id") or "")
                if tool_call_id and tool_call_id not in pending:
                    break
                pending.discard(tool_call_id)
                block.append(messages[index])
                index += 1
            blocks.append(block)
            continue
        blocks.append([message])
        index += 1
    return blocks


def _tail_block_index(
    blocks: list[list[dict[str, Any]]],
    keep_messages: int,
    char_limit: int,
) -> int:
    """Index of the first block in the protected tail.

    The tail is bounded by message count *and* characters: keeping a fixed
    number of messages is useless when each one carries a large write payload,
    because the "protected" tail alone can exceed the whole budget.
    """
    kept = 0
    chars = 0
    index = len(blocks)
    while index > 0 and kept < keep_messages:
        block_chars = sum(_message_chars(message) for message in blocks[index - 1])
        # Always keep at least the two newest blocks: that is the live step.
        if chars + block_chars > char_limit and kept > 0 and len(blocks) - index >= 2:
            break
        index -= 1
        kept += len(blocks[index])
        chars += block_chars
    return index


def _cap_message(message: dict[str, Any], limit: int) -> dict[str, Any]:
    content = message.get("content")
    if not isinstance(content, str) or len(content) <= limit:
        return message
    head_budget = int(limit * 0.7)
    tail_budget = max(limit - head_budget - 90, 0)
    capped = dict(message)
    capped["content"] = (
        content[:head_budget]
        + f"\n... [truncated {len(content) - head_budget - tail_budget} chars] ...\n"
        + (content[-tail_budget:] if tail_budget else "")
    )
    return capped


def _folded_summary(folded: list[list[dict[str, Any]]]) -> str:
    tools: dict[str, int] = {}
    requests: list[str] = []
    folded_count = 0
    for block in folded:
        for message in block:
            folded_count += 1
            role = message.get("role")
            if role == "tool":
                name = str(message.get("name") or "tool")
                tools[name] = tools.get(name, 0) + 1
            elif role == "user":
                text = " ".join(str(message.get("content") or "").split())
                if text:
                    requests.append(text[:200])

    parts = [
        f"[Earlier context folded to fit the model window: {folded_count} messages omitted]"
    ]
    if requests:
        parts.append("Earlier user requests: " + " | ".join(requests[:5]))
    if tools:
        top = ", ".join(
            f"{name}x{count}"
            for name, count in sorted(tools.items(), key=lambda item: -item[1])[:12]
        )
        parts.append("Tools already completed (outputs no longer shown): " + top)
    return "\n".join(parts)


def _shrink_oversized(
    messages: list[dict[str, Any]], max_chars: int
) -> list[dict[str, Any]]:
    """Last resort when block folding is not enough.

    A handful of huge messages can exceed the ceiling on their own (the tail is
    protected, or there is nothing left to fold). Cap them individually instead
    of sending a payload the provider will stall on.
    """
    if _total_chars(messages) <= max_chars:
        return messages
    per_message = max(max_chars // 4, 2000)
    last_index = len(messages) - 1
    result: list[dict[str, Any]] = []
    for index, message in enumerate(messages):
        # The two newest messages are the live working set.
        if index >= last_index - 1 or _message_chars(message) <= per_message:
            result.append(message)
            continue
        role = message.get("role")
        if role == "assistant" and message.get("tool_calls"):
            _shrink_tool_call_arguments(message, limit=max(per_message // 4, 400))
            result.append(message)
        elif role == "tool":
            content = message.get("content")
            if isinstance(content, str) and content:
                slim = dict(message)
                slim["content"] = summarize_tool_output(content, per_message)
                result.append(slim)
            else:
                result.append(message)
        else:
            result.append(_cap_message(message, per_message))
    return result


def enforce_context_budget(
    messages: list[dict[str, Any]],
    *,
    max_chars: int = 0,
    keep_recent: int = 40,
) -> list[dict[str, Any]]:
    """Fold the oldest atomic blocks until the payload fits ``max_chars``.

    Turn-based compression cannot bound a single-turn agentic run: one user
    request can produce hundreds of assistant/tool messages, so ``turn_starts``
    never grows past one and ``collapse_earliest_turn`` returns immediately.
    The payload then grows unbounded, and providers either reject it or stall
    until the client times out. This folds whole blocks from the front, so the
    tool_call/tool-result pairing stays valid.
    """
    if not messages or max_chars <= 0:
        return messages
    if _total_chars(messages) <= max_chars:
        return messages

    blocks = _split_atomic_blocks(messages)
    if len(blocks) < 2:
        return messages

    head_end = 0
    head_chars = 0
    # Protect the leading prompt block and the opening request. The task
    # description can sit after several system segments (plan hints, skill
    # hints...), so protect every leading system/user block until the first
    # assistant step, bounded so the head itself cannot eat the whole window.
    while head_end < len(blocks):
        if blocks[head_end][0].get("role") not in {"system", "user"}:
            break
        block_chars = sum(_message_chars(message) for message in blocks[head_end])
        if head_end > 0 and head_chars + block_chars > max_chars // 3:
            break
        head_chars += block_chars
        head_end += 1

    fold_end = _tail_block_index(
        blocks, max(keep_recent, 2), max(max_chars // 2, 4000)
    )
    if fold_end <= head_end:
        return _shrink_oversized(messages, max_chars)

    remaining = _total_chars(messages)
    folded: list[list[dict[str, Any]]] = []
    for block in blocks[head_end:fold_end]:
        if remaining <= max_chars:
            break
        remaining -= sum(_message_chars(message) for message in block)
        folded.append(block)
    if not folded:
        return _shrink_oversized(messages, max_chars)

    head = [
        _cap_message(message, max(max_chars // 3, 2000))
        for block in blocks[:head_end]
        for message in block
    ]
    rest = [
        message for block in blocks[head_end + len(folded) :] for message in block
    ]
    rebuilt = head + [{"role": "system", "content": _folded_summary(folded)}] + rest
    return _shrink_oversized(_drop_orphan_tool_messages(rebuilt), max_chars)


def _shrink_tool_call_arguments(
    message: dict[str, Any], limit: int = 400
) -> None:
    """Truncate oversized arguments on old tool calls.

    Writing a file stores the whole file in ``arguments``; keeping that history
    is pure payload with no reasoning value (the file is already on disk). Each
    oversized string field is cut down, keeping the rest of the JSON intact and
    valid so strict providers still accept the transcript.
    """
    for call in message.get("tool_calls") or []:
        function = call.get("function")
        if not isinstance(function, dict):
            continue
        arguments = function.get("arguments")
        if not isinstance(arguments, str) or len(arguments) <= limit:
            continue
        try:
            parsed = json.loads(arguments)
        except (TypeError, ValueError):
            continue
        if not isinstance(parsed, dict):
            continue
        slim: dict[str, Any] = {}
        shrunk = False
        for key, value in parsed.items():
            if isinstance(value, str) and len(value) > limit:
                slim[key] = (
                    value[:limit]
                    + f"... [{len(value) - limit} chars omitted; this call already ran]"
                )
                shrunk = True
            else:
                slim[key] = value
        if shrunk:
            function["arguments"] = json.dumps(slim, ensure_ascii=False)


def _truncate_old_tool_results(
    messages: list[dict[str, Any]],
    keep_turns: int,
    max_chars: int,
) -> None:
    settings = get_settings()
    summarize_threshold = settings.tool_result_summarize_threshold
    turn_starts = _find_turn_starts(messages)
    if len(turn_starts) <= keep_turns:
        cutoff_index = len(messages)
    else:
        cutoff_index = turn_starts[-keep_turns]

    # Tool-call arguments need their own cutoff: when a single user turn drives
    # hundreds of steps there is only one turn start, so the turn-based cutoff
    # protects everything and old write payloads are never trimmed.
    recent_keep = _int_setting(settings, "context_keep_recent_messages", 40)
    args_cutoff = min(cutoff_index, max(len(messages) - recent_keep, 0))

    for i, msg in enumerate(messages):
        role = msg.get("role")
        if role == "assistant":
            if i < args_cutoff:
                _shrink_tool_call_arguments(msg)
            continue
        if role != "tool":
            continue
        content = msg.get("content", "")
        if not isinstance(content, str) or not content:
            continue
        is_old_turn = i < cutoff_index
        limit = max_chars if is_old_turn else max(max_chars, summarize_threshold)
        threshold = max_chars if is_old_turn else summarize_threshold
        if len(content) > threshold:
            msg["content"] = summarize_tool_output(content, limit)


_SUMMARY_PREFIXES: tuple[str, ...] = (
    "Earlier context summary:",
    "Earlier step summary:",
)

# A collapsed turn can hold hundreds of steps. Feeding all of them into the
# summarisation request recreates the very payload explosion this module is
# meant to prevent, so the transcript is bounded.
_SUMMARIZE_TRANSCRIPT_MAX_CHARS = 20_000


def collapse_earliest_turn(
    messages: list[dict[str, Any]], *, llm: Any = None
) -> list[dict[str, Any]]:
    turn_starts = _find_turn_starts(messages)
    if len(turn_starts) < 2:
        return messages

    start = turn_starts[0]
    end = turn_starts[1]
    chunk = messages[start:end]

    # Fold a prior summary back into the new one so summaries accumulate instead
    # of fragmenting into one system message per collapsed turn.
    prior_summary = ""
    kept_head: list[dict[str, Any]] = []
    for msg in messages[:start]:
        content = str(msg.get("content", ""))
        if msg.get("role") == "system" and content.startswith(_SUMMARY_PREFIXES):
            prior_summary = content
        else:
            kept_head.append(msg)

    user_text = next((m.get("content", "") for m in chunk if m.get("role") == "user"), "")
    tools_used = [m.get("name", "") for m in chunk if m.get("role") == "tool"]
    summary = _summarize_turn(
        user_text, tools_used, chunk, llm=llm, prior_summary=prior_summary
    )

    rest = messages[end:]
    return kept_head + [{"role": "system", "content": summary}] + rest


def _summarize_turn(
    user_text: str,
    tools_used: list[str],
    chunk: list[dict[str, Any]],
    *,
    llm: Any = None,
    prior_summary: str = "",
) -> str:
    settings = get_settings()
    if settings.llm_memory_summarize_enabled:
        try:
            transcript_parts: list[str] = []
            if prior_summary:
                transcript_parts.append(prior_summary)
            used = len(prior_summary)
            for msg in chunk:
                role = msg.get("role", "")
                if role not in {"user", "assistant", "tool"}:
                    continue
                line = f"{role}: {str(msg.get('content', ''))[:800]}"
                if used + len(line) > _SUMMARIZE_TRANSCRIPT_MAX_CHARS:
                    break
                transcript_parts.append(line)
                used += len(line)
            client = llm
            if client is None:
                from agent.llm import LLMClient

                client = LLMClient()
            response = client.complete([
                {
                    "role": "system",
                    "content": (
                        "Summarize this agent turn in 2-4 sentences for long-term context. "
                        "If a prior summary is included, merge it into one cohesive summary. "
                        "Mention goal, key actions, and outcome."
                    ),
                },
                {"role": "user", "content": "\n".join(transcript_parts)},
            ])
            text = str(response.get("content", "")).strip()
            if text:
                # Keep the request verbatim: a 2-4 sentence summary silently
                # drops requirements, and the first collapsed turn is where the
                # task specification lives.
                return (
                    f"Earlier context summary: {text}\n"
                    f"Original request: {user_text[:2000]}"
                )
        except Exception:
            logger.debug("_summarize_turn suppressed exception", exc_info=True)
    base = (
        f"Earlier step summary: user asked {user_text!r}; "
        f"tools used {tools_used}; condensed prior context."
    )
    if prior_summary:
        return f"{prior_summary}\n{base}"
    return base


def _collapse_earliest_turn(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return collapse_earliest_turn(messages)


def _find_turn_starts(messages: list[dict[str, Any]]) -> list[int]:
    starts: list[int] = []
    for i, msg in enumerate(messages):
        if msg.get("role") == "user":
            starts.append(i)
    return starts
