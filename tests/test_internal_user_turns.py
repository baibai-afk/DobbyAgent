"""Agent-injected user turns must stay out of the UI, and the review gate must
not FAIL just because it cannot see the change.
"""

from __future__ import annotations

from agent.delivery import build_review_nudge, summarize_verification
from agent.delivery_review import run_delivery_review
from agent.memory import INTERNAL_TURN_PREFIX, TaskMemory, is_internal_user_message
from agent.session_store import get_session_detail_from_memory


def test_internal_turn_is_marked_and_recognised() -> None:
    mem = TaskMemory(session_id="s-internal")
    mem.add_user_message(build_review_nudge(["verify_upwork.py"], reason="missing diff"))
    mem.add_user_message("继续", internal=True)

    assert mem.messages[0]["content"].startswith("An independent review of")
    assert mem.messages[1]["content"].startswith(INTERNAL_TURN_PREFIX)
    assert is_internal_user_message(mem.messages[1]["content"])
    assert mem.messages[1]["content"].endswith("继续")


def test_internal_turns_are_hidden_from_session_history() -> None:
    mem = TaskMemory(session_id="s-hidden", title="Fix the build")
    mem.add_user_message("帮我把构建修好")
    mem.add_user_message(build_review_nudge(["app.py"], reason="broken import"), internal=True)
    mem.add_user_message("继续执行", internal=True)

    detail = get_session_detail_from_memory(mem)
    user_turns = [t["content"] for t in detail["turns"] if t["role"] == "user"]

    assert user_turns == ["帮我把构建修好"]
    assert detail["meta"]["user_turns"] == 1


def test_legacy_review_nudge_is_hidden_without_marker() -> None:
    legacy = build_review_nudge(["verify_upwork.py"], reason="no diff")
    assert is_internal_user_message(legacy)


def test_review_degrades_to_skip_without_reviewable_content() -> None:
    class _LLM:
        called = False

        def complete(self, messages, tools=None, *, prepared=False):
            type(self).called = True
            return {"content": "n/a\nVERDICT: FAIL — cannot see the change"}

    outcome = run_delivery_review(
        llm=_LLM(), changed=["does/not/exist_upwork.py"], workspace=None, timeout_s=5
    )

    assert outcome.verdict == "unknown"
    assert outcome.note == "no reviewable content"
    assert _LLM.called is False, "a review without content must not burn a model call"


def test_has_reviewable_context() -> None:
    from agent.delivery_review import collect_review_context_ex

    empty = collect_review_context_ex(["does/not/exist_upwork.py"], None)
    assert empty.has_content is False

    real = collect_review_context_ex(["src/agent/delivery_review.py"], None)
    assert real.has_content is True
    # Self-reference guard: this module's own source mentions the placeholder text,
    # which must not make a real review look empty.
    assert "delivery_review.py" in real.body


def test_summarize_verification_quotes_command_and_result() -> None:
    payload = (
        '{"command": "python -m pytest tests/ -q", "passed": true, '
        '"preview": "....\\n12 passed in 1.2s"}'
    )
    detail = summarize_verification(payload)

    assert "python -m pytest tests/ -q" in detail
    assert "12 passed" in detail


def test_summarize_verification_handles_raw_output() -> None:
    detail = summarize_verification("ran ruff check .\nAll checks passed!")
    assert "All checks passed!" in detail
