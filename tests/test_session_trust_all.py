"""Session "allow all commands" must silence every later approval in this session.

Regression guard: clicking the approval card's "allow all commands this session" sets
``memory.trust_non_whitelist_commands``; every subsequent tool call (any tool, any
arguments) must then run without prompting, including after a save/load roundtrip.
"""

from __future__ import annotations

import pytest

from agent.approval import requires_approval
from agent.interaction import apply_approval
from agent.memory import PendingInteraction, TaskMemory


def _memory() -> TaskMemory:
    return TaskMemory(session_id="test-trust-all")


def _approval_pending(mem: TaskMemory, command: str = "whoami") -> None:
    mem.pending = PendingInteraction(
        kind="approval",
        tool_call={"name": "run_command", "arguments": {"command": command}},
        step=1,
    )


def test_baseline_non_whitelisted_command_requires_approval() -> None:
    mem = _memory()
    assert requires_approval(
        "run_command", require_approval=True, arguments={"command": "whoami"}, memory=mem
    )


def test_trust_all_commands_silences_all_tools() -> None:
    mem = _memory()
    _approval_pending(mem)
    apply_approval(mem, True, trust_all_commands=True)

    assert mem.trust_non_whitelist_commands is True
    for tool, args in [
        ("run_command", {"command": "whoami"}),
        ("run_command", {"command": "shutdown /s"}),
        ("run_python", {"code": "import os"}),
        ("http_request", {"url": "https://example.com"}),
    ]:
        assert not requires_approval(
            tool,
            require_approval=True,
            arguments=args,
            memory=mem,
            trust_non_whitelist_commands=mem.trust_non_whitelist_commands,
        ), f"{tool} should be auto-approved after session trust-all"
        # Memory-only form: a call site that forgets the explicit flag must not
        # silently re-prompt the user either.
        assert not requires_approval(
            tool, require_approval=True, arguments=args, memory=mem
        ), f"{tool} should honour the memory flag without the explicit parameter"


def test_trust_all_commands_survives_save_load(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from agent import session_store

    monkeypatch.setattr(session_store, "_db_path", lambda: tmp_path / "sessions.db")
    mem = _memory()
    _approval_pending(mem)
    apply_approval(mem, True, trust_all_commands=True)
    session_store.save_session(mem, force=True)

    reloaded = session_store.load_session(mem.session_id)
    assert reloaded is not None
    assert reloaded.trust_non_whitelist_commands is True
    assert not requires_approval(
        "run_command", require_approval=True, arguments={"command": "whoami"}, memory=reloaded
    )
