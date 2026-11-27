"""Context budget enforcement for long single-turn agentic runs.

Regression guard for the failure mode where one user request drives hundreds of
tool steps: turn-based compression can never fold that away (there is only one
turn start), so the payload grew to megabytes and providers stalled until the
client timed out.
"""

from __future__ import annotations

import json

from agent.context import (
    _total_chars,
    _truncate_old_tool_results,
    compress_messages_for_memory,
    enforce_context_budget,
)


def _step(index: int, size: int = 2000) -> list[dict]:
    call_id = f"call_{index}"
    return [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": "write_file",
                        "arguments": json.dumps(
                            {"path": f"src/m{index}.py", "content": "x" * size},
                            ensure_ascii=False,
                        ),
                    },
                }
            ],
        },
        {
            "role": "tool",
            "tool_call_id": call_id,
            "name": "write_file",
            "content": ("ok " + "y" * size)[:size],
        },
    ]


def _long_single_turn(steps: int = 300, size: int = 2000) -> list[dict]:
    messages: list[dict] = [
        {"role": "system", "content": "You are a task agent."},
        {"role": "user", "content": "TASK-SPEC: build a roguelike game with a quiz system."},
    ]
    for index in range(steps):
        messages.extend(_step(index, size))
    return messages


def _orphan_tool_count(messages: list[dict]) -> int:
    pending: set[str] = set()
    orphans = 0
    for message in messages:
        if message.get("role") == "assistant":
            pending = {
                str(call.get("id")) for call in (message.get("tool_calls") or []) if call.get("id")
            }
        elif message.get("role") == "tool":
            if str(message.get("tool_call_id")) not in pending:
                orphans += 1
    return orphans


def test_single_turn_run_is_forced_within_budget() -> None:
    messages = _long_single_turn()
    assert _total_chars(messages) > 400_000

    folded = enforce_context_budget(messages, max_chars=80_000, keep_recent=40)

    assert len(folded) < len(messages)
    # The summary line itself is extra, so allow a small overshoot.
    assert _total_chars(folded) <= 90_000


def test_folding_never_orphans_tool_results() -> None:
    messages = _long_single_turn()
    folded = enforce_context_budget(messages, max_chars=50_000, keep_recent=20)
    assert _orphan_tool_count(folded) == 0


def test_opening_request_survives_folding() -> None:
    messages = _long_single_turn()
    folded = enforce_context_budget(messages, max_chars=40_000, keep_recent=20)
    joined = "\n".join(str(message.get("content") or "") for message in folded)
    assert "TASK-SPEC" in joined


def test_recent_tail_is_kept_verbatim() -> None:
    messages = _long_single_turn(steps=300, size=500)
    folded = enforce_context_budget(messages, max_chars=60_000, keep_recent=30)
    assert folded[-30:] == messages[-30:]


def test_zero_budget_disables_folding() -> None:
    messages = _long_single_turn(steps=50)
    assert enforce_context_budget(messages, max_chars=0) == messages


def test_under_budget_is_untouched() -> None:
    messages = _long_single_turn(steps=2, size=100)
    assert enforce_context_budget(messages, max_chars=1_000_000) == messages


def test_old_write_payloads_are_trimmed_and_stay_valid_json() -> None:
    messages = _long_single_turn(steps=80, size=5000)
    _truncate_old_tool_results(messages, keep_turns=8, max_chars=2000)

    old_assistants = [m for m in messages[:120] if m.get("role") == "assistant"]
    assert old_assistants
    for message in old_assistants:
        arguments = message["tool_calls"][0]["function"]["arguments"]
        parsed = json.loads(arguments)  # strict providers still parse this
        assert parsed["path"].startswith("src/m")
        assert len(parsed["content"]) < 5000


def test_compress_for_memory_bounds_a_long_single_turn(monkeypatch) -> None:
    from agent.config import get_settings
    from agent.memory import TaskMemory

    settings = get_settings()
    monkeypatch.setattr(settings, "context_max_chars", 50_000, raising=False)

    memory = TaskMemory(session_id="budget-regression")
    memory.messages = _long_single_turn(steps=200)

    view = compress_messages_for_memory(memory.messages, step=50, memory=memory)

    assert _total_chars(view) <= 60_000
    assert _orphan_tool_count(view) == 0
