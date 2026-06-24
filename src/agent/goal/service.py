from __future__ import annotations

import time

from agent.config import get_settings
from agent.goal.models import GoalState, SessionGoal
from agent.goal.store import append_goal_audit


class GoalTransitionError(ValueError):
    pass


class GoalService:
    def __init__(self, goal: SessionGoal | None = None) -> None:
        self.goal = goal

    @staticmethod
    def _settings() -> tuple[int, int, int]:
        settings = get_settings()
        return (
            settings.goal_default_budget,
            settings.goal_max_auto_resumes,
            settings.goal_blocker_threshold,
        )

    def start(
        self,
        session_id: str,
        description: str,
        *,
        token_baseline: int = 0,
        token_budget: int | None = None,
    ) -> SessionGoal:
        default_budget, max_resumes, _ = self._settings()
        goal = SessionGoal(
            session_id=session_id,
            description=description.strip(),
            state=GoalState.Active,
            token_baseline=token_baseline,
            token_budget=token_budget if token_budget is not None else default_budget,
            max_auto_resumes=max_resumes,
        )
        self.goal = goal
        append_goal_audit(goal, "start", {"description": description})
        return goal

    def _require_goal(self) -> SessionGoal:
        if self.goal is None:
            raise GoalTransitionError("No active session goal.")
        return self.goal

    def _transition(self, target: GoalState, *, reason: str, extra: dict | None = None) -> SessionGoal:
        goal = self._require_goal()
        if goal.state == GoalState.Complete:
            raise GoalTransitionError("Goal is complete and cannot be modified.")

        allowed: dict[GoalState, set[GoalState]] = {
            GoalState.Active: {
                GoalState.Paused,
                GoalState.Blocked,
                GoalState.BudgetLimited,
                GoalState.UsageLimited,
                GoalState.Complete,
            },
            GoalState.Paused: {GoalState.Active},
            GoalState.Blocked: {GoalState.Active},
            GoalState.BudgetLimited: {GoalState.Active},
            GoalState.UsageLimited: {GoalState.Active},
            GoalState.Complete: set(),
        }
        if target not in allowed.get(goal.state, set()):
            raise GoalTransitionError(
                f"Cannot transition from {goal.state.value} to {target.value}."
            )

        goal.state = target
        if target == GoalState.Complete:
            goal.completed_at = time.time()
        append_goal_audit(goal, reason, extra or {})
        return goal

    def pause(self) -> SessionGoal:
        return self._transition(GoalState.Paused, reason="pause")

    def resume(self, *, extra_budget: int = 0) -> SessionGoal:
        goal = self._require_goal()
        if goal.state == GoalState.Complete:
            raise GoalTransitionError("Goal is complete and cannot be resumed.")
        if extra_budget > 0:
            goal.token_budget += extra_budget
        if goal.state in {GoalState.Blocked, GoalState.BudgetLimited, GoalState.UsageLimited, GoalState.Paused}:
            goal.blocker_streak = 0
            goal.blocker_fingerprint = None
        return self._transition(GoalState.Active, reason="resume", extra={"extra_budget": extra_budget})

    def mark_complete(self) -> SessionGoal:
        goal = self._require_goal()
        goal.complete_requested = True
        return self._transition(GoalState.Complete, reason="complete")

    def cancel(self) -> None:
        if self.goal is None:
            return
        if self.goal.state == GoalState.Complete:
            raise GoalTransitionError("Cannot cancel a completed goal.")
        append_goal_audit(self.goal, "cancel", {})
        self.goal = None

    def check_budget(self) -> bool:
        goal = self._require_goal()
        return goal.tokens_used < goal.token_budget

    def apply_budget_limit(self) -> SessionGoal:
        return self._transition(GoalState.BudgetLimited, reason="budget_limited")

    def apply_blocked(self, *, reason: str) -> SessionGoal:
        return self._transition(GoalState.Blocked, reason="blocked", extra={"detail": reason})

    def record_blocker(self, fingerprint: str) -> SessionGoal:
        goal = self._require_goal()
        if goal.state != GoalState.Active:
            return goal
        _, _, threshold = self._settings()
        if goal.blocker_fingerprint == fingerprint:
            goal.blocker_streak += 1
        else:
            goal.blocker_fingerprint = fingerprint
            goal.blocker_streak = 1
        if goal.blocker_streak >= threshold:
            return self.apply_blocked(reason=fingerprint)
        return goal

    def clear_blocker(self) -> None:
        goal = self._require_goal()
        goal.blocker_fingerprint = None
        goal.blocker_streak = 0

    def update_tokens_used(self, total_session_tokens: int) -> SessionGoal:
        goal = self._require_goal()
        with goal._lock:
            goal.tokens_used = max(0, total_session_tokens - goal.token_baseline)
        return goal

    def apply_usage_limit(self) -> SessionGoal:
        return self._transition(GoalState.UsageLimited, reason="usage_limited")

    def record_progress(self, message: str) -> SessionGoal:
        goal = self._require_goal()
        goal.progress_message = message.strip()
        append_goal_audit(goal, "progress", {"message": goal.progress_message})
        return goal
