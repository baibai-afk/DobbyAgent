from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from agent.planner import should_plan
from agent.tools.schema_selector import CODE_EDIT_VERBS, CODE_KEYWORDS, CODE_PATH_HINTS

if TYPE_CHECKING:
    from agent.memory import AgentEvent, TaskMemory


@dataclass(frozen=True)
class TaskExecutionProfile:
    score: int
    level: str  # simple | moderate | complex
    reasons: tuple[str, ...]
    force_plan: bool = False
    max_steps_floor: int = 0
    paor_enabled: bool = False
    reflection_enabled: bool = False
    replan_enabled: bool = False
    dag_planning_enabled: bool = False
    memory_auto_recall: bool = False
    lessons_auto_recall: bool = False


def effective_bool(mem: TaskMemory | None, key: str) -> bool:
    from agent.config import get_settings

    settings = get_settings()
    base = bool(getattr(settings, key))
    if mem is None or mem.execution_profile is None:
        return base
    boost = bool(getattr(mem.execution_profile, key, False))
    return base or boost


def score_task_complexity(
    goal: str,
    *,
    plan_mode: bool = False,
    goal_mode: bool = False,
    attachment_count: int = 0,
    has_session_goal: bool = False,
) -> tuple[int, tuple[str, ...]]:
    from agent.config import get_settings

    settings = get_settings()
    if not settings.task_complexity_auto_enabled:
        return 0, ()

    text = (goal or "").strip()
    if not text:
        return 0, ()

    score = 0
    reasons: list[str] = []

    if plan_mode:
        score += 5
        reasons.append("Plan 模式")
    if goal_mode or has_session_goal:
        score += 4
        reasons.append("Goal 模式")
    if should_plan(text):
        score += 3
        reasons.append("多步骤任务信号")
    if CODE_KEYWORDS.search(text) or CODE_EDIT_VERBS.search(text) or CODE_PATH_HINTS.search(text):
        score += 2
        reasons.append("代码/文件操作")
    if len(text) >= 200:
        score += 2
        reasons.append("较长描述")
    if len(text) >= 400:
        score += 2
        reasons.append("超长描述")
    if attachment_count > 0:
        bump = min(attachment_count, 3)
        score += bump
        reasons.append(f"附件 ×{attachment_count}")
    if settings.planning_min_chars and len(text) < settings.planning_min_chars and score >= 3:
        # Short but structurally complex (e.g. numbered refactor checklist).
        if any(marker in text for marker in ("1.", "1)", "- ", "* ")):
            score += 2
            reasons.append("结构化步骤")

    return score, tuple(reasons)


def build_execution_profile(
    score: int,
    reasons: tuple[str, ...],
    *,
    is_new_session: bool,
) -> TaskExecutionProfile | None:
    from agent.config import get_settings

    settings = get_settings()
    if not settings.task_complexity_auto_enabled or score <= 0:
        return None

    moderate = settings.task_complexity_moderate_threshold
    complex_threshold = settings.task_complexity_complex_threshold

    if score >= complex_threshold:
        return TaskExecutionProfile(
            score=score,
            level="complex",
            reasons=reasons,
            force_plan=True,
            max_steps_floor=settings.task_complexity_max_steps_complex,
            paor_enabled=True,
            reflection_enabled=True,
            replan_enabled=True,
            dag_planning_enabled=settings.enable_planning,
            memory_auto_recall=True,
            lessons_auto_recall=True,
        )

    if score >= moderate:
        return TaskExecutionProfile(
            score=score,
            level="moderate",
            reasons=reasons,
            force_plan=is_new_session,
            max_steps_floor=settings.task_complexity_max_steps_moderate,
            paor_enabled=True,
            reflection_enabled=False,
            replan_enabled=False,
            dag_planning_enabled=False,
            memory_auto_recall=False,
            lessons_auto_recall=False,
        )

    return None


def apply_task_complexity(
    mem: TaskMemory,
    goal: str,
    *,
    plan_mode: bool = False,
    goal_mode: bool = False,
    is_new_session: bool,
) -> AgentEvent | None:
    from agent.memory import AgentEvent

    score, reasons = score_task_complexity(
        goal,
        plan_mode=plan_mode,
        goal_mode=goal_mode,
        attachment_count=len(mem.attachments),
        has_session_goal=mem.session_goal is not None,
    )
    profile = build_execution_profile(score, reasons, is_new_session=is_new_session)
    mem.execution_profile = profile
    if profile is None:
        return None

    reason_text = "、".join(profile.reasons[:4]) if profile.reasons else ""
    from agent.i18n.messages import agent_msg, locale_from_mem

    loc = locale_from_mem(mem)
    level_key = {"moderate": "level_moderate", "complex": "level_complex"}.get(profile.level)
    level_label = agent_msg(level_key, loc) if level_key else profile.level
    content = agent_msg(
        "task_complexity",
        loc,
        level=level_label,
        score=profile.score,
    )
    if reason_text:
        content = agent_msg("task_complexity_reasons", loc, base=content, reasons=reason_text)
    return AgentEvent(
        type="status",
        content=content,
        metadata={
            "phase": "task_complexity",
            "score": profile.score,
            "level": profile.level,
            "reasons": list(profile.reasons),
            "enhancements": {
                "force_plan": profile.force_plan,
                "max_steps_floor": profile.max_steps_floor,
                "paor_enabled": profile.paor_enabled,
                "reflection_enabled": profile.reflection_enabled,
                "replan_enabled": profile.replan_enabled,
                "dag_planning_enabled": profile.dag_planning_enabled,
                "memory_auto_recall": profile.memory_auto_recall,
                "lessons_auto_recall": profile.lessons_auto_recall,
            },
        },
    )


def effective_max_steps(mem: TaskMemory, loop_max_steps: int, *, plan_len: int = 0) -> int:
    if loop_max_steps <= 0:
        return loop_max_steps
    floor = 0
    profile = mem.execution_profile
    if profile is not None and profile.max_steps_floor > 0:
        floor = profile.max_steps_floor
    if plan_len > 0:
        floor = max(floor, plan_len * 2 + 5)
    if floor <= 0:
        return loop_max_steps
    return max(loop_max_steps, floor)
