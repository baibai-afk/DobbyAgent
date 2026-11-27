from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from agent.config import get_settings
from agent.task_complexity import effective_bool
from agent.reasoning.plan import PlanNode, _activate_ready_nodes, active_nodes
from agent.reasoning.reflect import ReflectionVerdict

if TYPE_CHECKING:
    from agent.llm import LLMClient
    from agent.memory import TaskMemory
    from agent.reasoning.observe import StepObservation


@dataclass
class ReplanResult:
    mode: str
    message: str
    added_nodes: list[str]
    metadata: dict[str, Any]


def _next_replan_id(nodes: list[PlanNode]) -> str:
    max_num = 0
    for node in nodes:
        for prefix in ("r", "n"):
            if node.id.startswith(prefix) and node.id[len(prefix) :].isdigit():
                max_num = max(max_num, int(node.id[len(prefix) :]))
    return f"r{max_num + 1}"


def _done_node_ids(nodes: list[PlanNode]) -> list[str]:
    return [node.id for node in nodes if node.status in {"done", "skipped"}]


def replan_incremental(
    mem: TaskMemory,
    verdict: ReflectionVerdict,
    observation: StepObservation,
) -> ReplanResult | None:
    from agent.i18n.messages import agent_msg, locale_from_mem

    if not effective_bool(mem, "replan_enabled"):
        return None
    settings = get_settings()
    if mem.replan_count >= settings.replan_max_count:
        return None

    loc = locale_from_mem(mem)
    task_hint = observation.failure_summaries[0] if observation.failure_summaries else verdict.summary
    if task_hint:
        alt_task = agent_msg("replan_alt_task", loc, hint=task_hint[:120])
    else:
        alt_task = agent_msg("replan_alt_task_generic", loc)

    added: list[str] = []
    if mem.plan_nodes:
        for node in active_nodes(mem.plan_nodes):
            node.status = "skipped"
        deps = _done_node_ids(mem.plan_nodes)
        new_id = _next_replan_id(mem.plan_nodes)
        mem.plan_nodes.append(
            PlanNode(id=new_id, task=alt_task, deps=deps, status="pending")
        )
        added.append(new_id)
        _activate_ready_nodes(mem.plan_nodes)
        mem.replan_count += 1
        return ReplanResult(
            mode="incremental",
            message=agent_msg("replan_added_node", loc, node_id=new_id, task=task_hint[:60]),
            added_nodes=added,
            metadata={"skipped_active": True},
        )

    if mem.subtasks:
        idx = min(max(observation.step - 1, 0), len(mem.subtasks) - 1)
        mem.subtasks[idx] = alt_task
        mem.replan_count += 1
        added.append(f"subtask_{idx + 1}")
        return ReplanResult(
            mode="incremental",
            message=agent_msg("replan_replaced_subtask", loc, index=idx + 1),
            added_nodes=added,
            metadata={"subtask_index": idx + 1},
        )

    return None


def replan_full(
    goal: str,
    mem: TaskMemory,
    observation: StepObservation,
    verdict: ReflectionVerdict,
    llm: LLMClient,
) -> ReplanResult | None:
    if not effective_bool(mem, "replan_enabled"):
        return None
    settings = get_settings()
    if mem.replan_count >= settings.replan_max_count:
        return None
    if mem.last_full_replan_step and observation.step - mem.last_full_replan_step < settings.replan_full_cooldown_steps:
        return None

    from agent.planner import run_dag_planning, run_planning

    completed = [
        f"[{node.status}] {node.id}: {node.task}"
        for node in mem.plan_nodes
        if node.status in {"done", "skipped"}
    ]
    context = (
        f"Original goal: {goal}\n"
        f"Previous reasoning: {mem.plan_reasoning}\n"
        f"Completed/skipped nodes:\n" + "\n".join(completed or ["(none)"]) + "\n"
        f"Observation: {observation.failure_summaries or observation.success_summaries}\n"
        f"Reflection: {verdict.summary}\n"
        "Produce a revised plan for REMAINING work only. Do not repeat completed steps."
    )

    preserved = [node for node in mem.plan_nodes if node.status in {"done", "skipped"}]
    added: list[str] = []

    if effective_bool(mem, "dag_planning_enabled"):
        dag_result = run_dag_planning(context, llm)
        if dag_result is None:
            return None
        new_nodes = [node for node in dag_result.nodes if node.id not in {n.id for n in preserved}]
        for node in new_nodes:
            node.status = "pending"
        mem.plan_nodes = preserved + new_nodes
        mem.plan_reasoning = dag_result.reasoning
        from agent.reasoning.plan import nodes_to_subtasks

        mem.subtasks = nodes_to_subtasks(mem.plan_nodes)
        _activate_ready_nodes(mem.plan_nodes)
        added = [node.id for node in new_nodes]
    else:
        subtasks = run_planning(context, llm)
        if not subtasks:
            return None
        mem.subtasks = [node.task for node in preserved] + subtasks
        mem.plan_nodes = preserved
        added = [f"subtask_{i}" for i in range(len(mem.subtasks) - len(preserved), len(mem.subtasks))]

    mem.replan_count += 1
    mem.last_full_replan_step = observation.step
    from agent.i18n.messages import agent_msg, locale_from_mem

    return ReplanResult(
        mode="full",
        message=agent_msg("replan_full_applied", locale_from_mem(mem)),
        added_nodes=added,
        metadata={"preserved_count": len(preserved)},
    )
