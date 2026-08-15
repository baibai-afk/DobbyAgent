from __future__ import annotations

from agent.memory import PendingInteraction, TaskMemory


def apply_approval(memory: TaskMemory, approved: bool, *, trust_session: bool = False) -> None:
    if memory.pending is None or memory.pending.kind != "approval":
        raise ValueError("No pending approval on this session.")
    from agent.security.audit import log_approval_decision

    tool_name = str(memory.pending.tool_call.get("name", ""))
    log_approval_decision(
        tool=tool_name,
        approved=approved,
        session_id=memory.session_id,
        run_id=memory.trace_run_id,
    )
    if approved and trust_session and tool_name:
        from agent.config import get_settings

        if get_settings().session_trust_approvals:
            memory.trust_tool(tool_name)
    memory.pending.approved = approved


def apply_answer(memory: TaskMemory, answer: str) -> None:
    if memory.pending is None or memory.pending.kind != "ask_user":
        raise ValueError("No pending question on this session.")
    memory.pending.answer = answer.strip()


def apply_skill_proposal(memory: TaskMemory, approved: bool) -> None:
    if memory.pending is None or memory.pending.kind != "skill_proposal":
        raise ValueError("No pending skill proposal on this session.")
    memory.pending.approved = approved


def clear_pending(memory: TaskMemory) -> None:
    memory.pending = None
