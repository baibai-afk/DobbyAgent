from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any



from agent.config import get_settings

from agent.llm import LLMClient

from agent.prompts import build_dag_planning_prompt, build_planning_prompt

from agent.reasoning.plan import PlanNode, PlanResult, nodes_to_subtasks, parse_plan_response



MULTI_STEP_KEYWORDS = ("并", "然后", "首先", "接着", "之后", "同时", "再")

EN_MULTI_STEP_KEYWORDS = (
    "and then",
    "first",
    "then",
    "next",
    "after that",
    "finally",
    "step 1",
    "step 2",
    "phase",
    "implement",
    "refactor",
    "additionally",
    "followed by",
)

ALTERNATIVES_KEYWORDS = ("方案", "选型", "选择", "对比", "alternative", "option")

COMPOUND_PATTERNS = (
    re.compile(r"统计.+生成"),
    re.compile(r"读取.+写"),
    re.compile(r"分析.+创建"),
)

EN_COMPOUND_PATTERNS = (
    re.compile(r"\bread.+(write|save|create|update)\b", re.IGNORECASE),
    re.compile(r"\banaly[sz]e.+(create|generate|build|write)\b", re.IGNORECASE),
    re.compile(r"\bfix.+(test|run|deploy|build)\b", re.IGNORECASE),
    re.compile(r"\bimplement.+(and|then)\b", re.IGNORECASE),
)

NUMBERED_LIST_PATTERN = re.compile(r"(?:^|\n)\s*\d+[\.)]\s+\S", re.MULTILINE)
BULLET_LIST_PATTERN = re.compile(r"(?:^|\n)\s*[-*]\s+\S", re.MULTILINE)



_plan_cache: dict[str, list[str]] = {}

_dag_plan_cache: dict[str, PlanResult] = {}

_PLAN_CACHE_MAX = 64


@dataclass
class PlanningOutcome:
    subtasks: list[str] = field(default_factory=list)
    dag: PlanResult | None = None
    needs_clarification: bool = False
    questions: list[str] = field(default_factory=list)


def _parse_clarification_questions(data: dict[str, Any]) -> list[str]:
    if not data.get("needs_clarification"):
        return []
    raw = data.get("questions", [])
    if not isinstance(raw, list):
        return []
    return [str(q).strip() for q in raw if str(q).strip()]


def _parse_planning_json(content: str) -> tuple[list[str], list[str]]:
    data = _extract_planning_json(content)
    if not data:
        return [], []
    questions = _parse_clarification_questions(data)
    if questions:
        return [], questions
    subtasks = data.get("subtasks", [])
    if isinstance(subtasks, list):
        return [str(item).strip() for item in subtasks if str(item).strip()], []
    return [], []


def _extract_planning_json(content: str) -> dict[str, Any] | None:
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL)
    if fenced:
        content = fenced.group(1)
    try:
        data = json.loads(content)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{[^{}]*\"(?:subtasks|needs_clarification)\"[^{}]*\}", content, re.DOTALL)
    if match:
        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
    return None


def run_planning_outcome(goal: str, llm: LLMClient) -> PlanningOutcome:
    settings = get_settings()
    if settings.dag_planning_enabled:
        dag_result = run_dag_planning(goal, llm)
        if dag_result is not None:
            return PlanningOutcome(subtasks=nodes_to_subtasks(dag_result.nodes), dag=dag_result)
        return PlanningOutcome()

    cache_key = goal.strip()
    if cache_key in _plan_cache:
        return PlanningOutcome(subtasks=list(_plan_cache[cache_key]))

    messages = [
        {"role": "system", "content": build_planning_prompt()},
        {"role": "user", "content": goal},
    ]
    try:
        response = llm.complete(messages=messages, tools=None)
    except RuntimeError:
        return PlanningOutcome()

    content = response["content"].strip()
    if not content:
        return PlanningOutcome()

    subtasks, questions = _parse_planning_json(content)
    if questions:
        return PlanningOutcome(needs_clarification=True, questions=questions)
    if subtasks and cache_key:
        if len(_plan_cache) >= _PLAN_CACHE_MAX:
            _plan_cache.pop(next(iter(_plan_cache)))
        _plan_cache[cache_key] = list(subtasks)
    return PlanningOutcome(subtasks=subtasks)



def should_plan(goal: str) -> bool:

    settings = get_settings()

    if not settings.enable_planning:

        return False

    stripped = goal.strip()

    long_enough = len(stripped) > settings.planning_min_chars

    has_signal = _has_multi_step_signal(stripped)

    if settings.planning_require_keyword:

        return long_enough and has_signal

    return long_enough or has_signal





def _has_multi_step_signal(goal: str) -> bool:
    if any(kw in goal for kw in MULTI_STEP_KEYWORDS):
        return True

    lower = goal.lower()
    if any(kw in lower for kw in EN_MULTI_STEP_KEYWORDS):
        return True

    if any(pattern.search(goal) for pattern in COMPOUND_PATTERNS):
        return True

    if any(pattern.search(goal) for pattern in EN_COMPOUND_PATTERNS):
        return True

    if NUMBERED_LIST_PATTERN.search(goal) or BULLET_LIST_PATTERN.search(goal):
        return True

    return False





def run_planning(goal: str, llm: LLMClient) -> list[str]:

    settings = get_settings()

    if settings.dag_planning_enabled:

        result = run_dag_planning(goal, llm)

        if result is not None:

            return nodes_to_subtasks(result.nodes)

    cache_key = goal.strip()

    if cache_key in _plan_cache:

        return list(_plan_cache[cache_key])



    messages = [

        {"role": "system", "content": build_planning_prompt()},

        {"role": "user", "content": goal},

    ]

    try:

        response = llm.complete(messages=messages, tools=None)

    except RuntimeError:

        return []



    content = response["content"].strip()

    if not content:

        return []



    subtasks, questions = _parse_planning_json(content)
    if questions:
        return []

    if subtasks and cache_key:

        if len(_plan_cache) >= _PLAN_CACHE_MAX:

            _plan_cache.pop(next(iter(_plan_cache)))

        _plan_cache[cache_key] = list(subtasks)

    return subtasks





def run_dag_planning(goal: str, llm: LLMClient) -> PlanResult | None:

    cache_key = goal.strip()

    if cache_key in _dag_plan_cache:

        cached = _dag_plan_cache[cache_key]

        return PlanResult(
            reasoning=cached.reasoning,
            nodes=[PlanNode.from_dict(n.to_dict()) for n in cached.nodes],
        )



    user_content = goal

    settings = get_settings()

    if settings.plan_with_alternatives and settings.reasoning_alternatives_enabled:

        if any(kw in goal for kw in ALTERNATIVES_KEYWORDS):

            from agent.tools.reason_tools import ReasonAlternativesTool



            alt = ReasonAlternativesTool().run(problem=goal, num_options=3)

            if alt.success:

                user_content = f"{goal}\n\nPrior alternatives analysis:\n{alt.output}"



    messages = [

        {"role": "system", "content": build_dag_planning_prompt()},

        {"role": "user", "content": user_content},

    ]

    try:

        response = llm.complete(messages=messages, tools=None)

    except RuntimeError:

        return None



    content = response["content"].strip()

    if not content:

        return None



    data = _extract_planning_json(content)
    if data:
        questions = _parse_clarification_questions(data)
        if questions:
            return None

    result = parse_plan_response(content)

    if result is None:

        subtasks, questions = _parse_planning_json(content)

        if questions or not subtasks:

            return None



        nodes = [

            PlanNode(id=f"n{i + 1}", task=t, deps=[f"n{i}"] if i > 0 else [])

            for i, t in enumerate(subtasks)

        ]

        result = PlanResult(reasoning="", nodes=nodes)



    if cache_key:

        if len(_dag_plan_cache) >= _PLAN_CACHE_MAX:

            _dag_plan_cache.pop(next(iter(_dag_plan_cache)))

        _dag_plan_cache[cache_key] = result

    return result





def clear_plan_cache() -> None:

    _plan_cache.clear()

    _dag_plan_cache.clear()





def _parse_subtasks(content: str) -> list[str]:

    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL)

    if fenced:

        content = fenced.group(1)



    try:

        data = json.loads(content)

        subtasks = data.get("subtasks", [])

        if isinstance(subtasks, list):

            return [str(item).strip() for item in subtasks if str(item).strip()]

    except json.JSONDecodeError:

        pass



    match = re.search(r"\{[^{}]*\"subtasks\"\s*:\s*\[.*?\][^{}]*\}", content, re.DOTALL)

    if match:

        try:

            data = json.loads(match.group(0))

            subtasks = data.get("subtasks", [])

            if isinstance(subtasks, list):

                return [str(item).strip() for item in subtasks if str(item).strip()]

        except json.JSONDecodeError:

            pass



    return []

