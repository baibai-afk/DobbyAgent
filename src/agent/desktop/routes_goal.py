from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from agent.desktop.schemas import GoalActionRequest
from agent.goal.commands import execute_goal_command, format_goal_status
from agent.goal.models import GoalState
from agent.goal.parser import GoalCommand
from agent.goal.service import GoalTransitionError
from agent.memory import TaskMemory
from agent.session_store import load_session, save_session

router = APIRouter(prefix="/api/sessions", tags=["goal"])


def _goal_payload(goal) -> dict[str, Any] | None:
    if goal is None:
        return None
    data = goal.to_dict()
    data["budget_pct"] = goal.budget_pct
    data["budget_remaining"] = goal.budget_remaining
    return data


def _sync_runtime(session_id: str, memory: TaskMemory) -> None:
    from agent.desktop import chat as chat_mod

    runtime = chat_mod.get_runtime(session_id)
    if runtime is not None:
        runtime.memory = memory


def _cancel_active_goal(memory: TaskMemory) -> None:
    goal = memory.session_goal
    if goal is None or goal.state == GoalState.Complete:
        return
    try:
        execute_goal_command(memory, GoalCommand(action="cancel"))
    except GoalTransitionError:
        memory.session_goal = None


def prepare_turn_goal(memory: TaskMemory, message: str) -> str | None:
    """Start a turn-scoped goal for one desktop chat message."""
    if not message.strip() or not memory.session_id:
        return None

    _cancel_active_goal(memory)
    try:
        return execute_goal_command(
            memory,
            GoalCommand(action="start", description=message.strip()),
        )
    except GoalTransitionError as exc:
        raise ValueError(str(exc)) from exc


def finalize_turn_goal(memory: TaskMemory) -> None:
    """Legacy helper: cancel a turn-scoped goal (unused by desktop chat stream)."""
    _cancel_active_goal(memory)


# Backward-compatible alias
def prepare_goal_for_chat(memory: TaskMemory, message: str, *, goal_mode: bool) -> str | None:
    if not goal_mode:
        return None
    return prepare_turn_goal(memory, message)


def _load_session_memory(session_id: str) -> TaskMemory | None:
    memory = load_session(session_id)
    if memory is not None:
        return memory
    from agent.desktop.chat import get_runtime

    runtime = get_runtime(session_id)
    if runtime is not None:
        return runtime.memory
    return None


@router.get("/{session_id}/goal")
def api_get_goal(session_id: str) -> dict[str, Any]:
    memory = _load_session_memory(session_id)
    if memory is None:
        raise HTTPException(status_code=404, detail="Session not found")
    goal = memory.session_goal
    return {
        "goal": _goal_payload(goal),
        "status_text": format_goal_status(goal),
    }


@router.post("/{session_id}/goal")
def api_goal_action(session_id: str, body: GoalActionRequest) -> dict[str, Any]:
    memory = _load_session_memory(session_id)
    if memory is None:
        raise HTTPException(status_code=404, detail="Session not found")

    action = body.action
    mapping: dict[str, GoalCommand] = {
        "start": GoalCommand(action="start", description=body.description or ""),
        "pause": GoalCommand(action="pause"),
        "resume": GoalCommand(action="resume"),
        "status": GoalCommand(action="status"),
        "cancel": GoalCommand(action="cancel"),
    }
    cmd = mapping.get(action)
    if cmd is None:
        raise HTTPException(status_code=400, detail=f"Unknown action: {action}")
    if action == "start" and not cmd.description.strip():
        raise HTTPException(status_code=400, detail="description is required for start")

    try:
        message = execute_goal_command(memory, cmd)
    except (GoalTransitionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    save_session(memory, force=True)
    _sync_runtime(session_id, memory)
    return {
        "message": message,
        "goal": _goal_payload(memory.session_goal),
        "status_text": format_goal_status(memory.session_goal),
    }
