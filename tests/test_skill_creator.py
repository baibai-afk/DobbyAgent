from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from agent.goal.models import GoalState, SessionGoal
from agent.memory import AgentEvent, TaskMemory
from agent.skills.creator import (
    is_worth_auto_save,
    maybe_auto_create_skill,
    should_persist_skill,
)


def _tool_calls(n: int, name: str = "read_file") -> list[AgentEvent]:
    return [AgentEvent(type="tool_call", content=name, metadata={}) for _ in range(n)]


def _memory(
    *,
    steps: int = 0,
    failures: dict[str, int] | None = None,
    failure_events: int = 0,
    session_goal: SessionGoal | None = None,
    skill_saved: str | None = None,
) -> TaskMemory:
    events: list[AgentEvent] = _tool_calls(steps)
    for _ in range(failure_events):
        events.append(
            AgentEvent(
                type="tool_result",
                content="failed",
                metadata={"success": False},
            )
        )
    events.append(AgentEvent(type="final", content="done"))
    memory = TaskMemory(events=events, tool_failures=failures or {})
    memory.session_goal = session_goal
    memory.skill_saved = skill_saved
    return memory


def _apply_skill_settings(mock_settings: MagicMock) -> None:
    mock_settings.return_value.skills_auto_create = True
    mock_settings.return_value.skills_auto_create_min_steps = 8
    mock_settings.return_value.skills_auto_create_min_tools = 1
    mock_settings.return_value.max_steps = 15


@patch("agent.skills.creator.get_settings")
def test_is_worth_auto_save_rejects_easy_task(mock_settings: MagicMock) -> None:
    _apply_skill_settings(mock_settings)
    memory = _memory(steps=10)
    assert is_worth_auto_save(memory) is False


@patch("agent.skills.creator.get_settings")
def test_is_worth_auto_save_multiple_failures(mock_settings: MagicMock) -> None:
    _apply_skill_settings(mock_settings)
    memory = _memory(steps=5, failures={"run_command": 2})
    assert is_worth_auto_save(memory) is True


@patch("agent.skills.creator.get_settings")
def test_is_worth_auto_save_goal_blocked(mock_settings: MagicMock) -> None:
    _apply_skill_settings(mock_settings)
    goal = SessionGoal(session_id="s1", description="x", state=GoalState.Blocked)
    memory = _memory(steps=3, session_goal=goal)
    assert is_worth_auto_save(memory) is True


@patch("agent.skills.creator.get_settings")
def test_is_worth_auto_save_goal_resume_count(mock_settings: MagicMock) -> None:
    _apply_skill_settings(mock_settings)
    goal = SessionGoal(session_id="s1", description="x", resume_count=2)
    memory = _memory(steps=3, session_goal=goal)
    assert is_worth_auto_save(memory) is True


@patch("agent.skills.creator.get_settings")
def test_is_worth_auto_save_near_step_limit(mock_settings: MagicMock) -> None:
    _apply_skill_settings(mock_settings)
    memory = _memory(steps=14)
    assert is_worth_auto_save(memory) is True


@patch("agent.skills.creator.get_settings")
def test_is_worth_auto_save_min_steps_with_failure(mock_settings: MagicMock) -> None:
    _apply_skill_settings(mock_settings)
    memory = _memory(steps=8, failures={"read_file": 1})
    assert is_worth_auto_save(memory) is True


def test_should_persist_skill_yes() -> None:
    llm = MagicMock()
    llm.complete.return_value = {"content": '{"persist": true}'}
    assert should_persist_skill(llm, "summary") is True


def test_should_persist_skill_no() -> None:
    llm = MagicMock()
    llm.complete.return_value = {"content": '{"persist": false}'}
    assert should_persist_skill(llm, "summary") is False


@patch("agent.skills.creator.get_settings")
def test_maybe_auto_create_skill_skips_easy_task(
    mock_settings: MagicMock, tmp_path: Path
) -> None:
    _apply_skill_settings(mock_settings)
    mock_settings.return_value.resolve_workspace.return_value = tmp_path
    memory = _memory(steps=10)
    llm = MagicMock()
    result = maybe_auto_create_skill(memory, llm)
    assert result is None
    llm.complete.assert_not_called()


@patch("agent.skills.creator.get_settings")
def test_maybe_auto_create_skill_skips_when_llm_says_no(
    mock_settings: MagicMock, tmp_path: Path
) -> None:
    _apply_skill_settings(mock_settings)
    mock_settings.return_value.resolve_workspace.return_value = tmp_path
    memory = _memory(steps=5, failures={"run_command": 2})
    llm = MagicMock()
    llm.complete.return_value = {"content": '{"persist": false}'}
    result = maybe_auto_create_skill(memory, llm)
    assert result is None
