from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class PlanNode:
    id: str
    task: str
    deps: list[str] = field(default_factory=list)
    status: str = "pending"  # pending | active | done | skipped

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "task": self.task,
            "deps": list(self.deps),
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PlanNode:
        return cls(
            id=str(data["id"]),
            task=str(data.get("task", "")),
            deps=[str(d) for d in data.get("deps", [])],
            status=str(data.get("status", "pending")),
        )


@dataclass
class PlanResult:
    reasoning: str
    nodes: list[PlanNode]


def nodes_to_subtasks(nodes: list[PlanNode]) -> list[str]:
    ordered = topological_order(nodes)
    if ordered:
        return [node.task for node in ordered]
    return [node.task for node in nodes]


def parse_plan_response(content: str) -> PlanResult | None:
    data = _extract_json(content)
    if not data:
        return None

    reasoning = str(data.get("reasoning", "")).strip()

    if "nodes" in data and isinstance(data["nodes"], list):
        nodes = _parse_nodes(data["nodes"])
        if nodes and _validate_dag(nodes):
            _activate_ready_nodes(nodes)
            return PlanResult(reasoning=reasoning, nodes=nodes)

    subtasks = data.get("subtasks", [])
    if isinstance(subtasks, list) and subtasks:
        nodes = [
            PlanNode(id=f"n{i + 1}", task=_sanitize_plan_task(str(t).strip()), deps=[f"n{i}"] if i > 0 else [])
            for i, t in enumerate(subtasks)
            if str(t).strip()
        ]
        if nodes:
            _activate_ready_nodes(nodes)
            return PlanResult(reasoning=reasoning, nodes=nodes)

    return None


def _parse_nodes(raw_nodes: list[Any]) -> list[PlanNode]:
    nodes: list[PlanNode] = []
    for item in raw_nodes:
        if not isinstance(item, dict):
            continue
        node_id = str(item.get("id", "")).strip()
        task = str(item.get("task", "")).strip()
        if not node_id or not task:
            continue
        task = _sanitize_plan_task(task)
        deps = [str(d) for d in item.get("deps", []) if str(d).strip()]
        status = str(item.get("status", "pending"))
        nodes.append(PlanNode(id=node_id, task=task, deps=deps, status=status))
    return nodes


def _validate_dag(nodes: list[PlanNode]) -> bool:
    ids = {node.id for node in nodes}
    if len(ids) != len(nodes):
        return False
    for node in nodes:
        if any(dep not in ids for dep in node.deps):
            return False
    return not _has_cycle(nodes)


def _has_cycle(nodes: list[PlanNode]) -> bool:
    ids = {node.id for node in nodes}
    graph = {node.id: list(node.deps) for node in nodes}
    visiting: set[str] = set()
    visited: set[str] = set()

    def dfs(node_id: str) -> bool:
        if node_id in visiting:
            return True
        if node_id in visited:
            return False
        visiting.add(node_id)
        for dep in graph.get(node_id, []):
            if dep in ids and dfs(dep):
                return True
        visiting.remove(node_id)
        visited.add(node_id)
        return False

    return any(dfs(node_id) for node_id in ids)


def topological_order(nodes: list[PlanNode]) -> list[PlanNode]:
    if not _validate_dag(nodes):
        return []
    by_id = {node.id: node for node in nodes}
    indegree = {node.id: 0 for node in nodes}
    for node in nodes:
        for dep in node.deps:
            if dep in indegree:
                indegree[node.id] += 1
    ready = [node_id for node_id, degree in indegree.items() if degree == 0]
    ordered: list[PlanNode] = []
    while ready:
        ready.sort()
        current = ready.pop(0)
        ordered.append(by_id[current])
        for node in nodes:
            if current in node.deps:
                indegree[node.id] -= 1
                if indegree[node.id] == 0:
                    ready.append(node.id)
    if len(ordered) != len(nodes):
        return []
    return ordered


def ready_nodes(nodes: list[PlanNode]) -> list[PlanNode]:
    done = {node.id for node in nodes if node.status in {"done", "skipped"}}
    return [
        node
        for node in nodes
        if node.status == "pending" and all(dep in done for dep in node.deps)
    ]


def active_nodes(nodes: list[PlanNode]) -> list[PlanNode]:
    return [node for node in nodes if node.status == "active"]


def _activate_ready_nodes(nodes: list[PlanNode]) -> None:
    for node in nodes:
        if node.status == "active":
            return
    ready = ready_nodes(nodes)
    for node in ready:
        node.status = "active"


def mark_node_done(nodes: list[PlanNode], node_id: str) -> bool:
    by_id = {node.id: node for node in nodes}
    if node_id not in by_id:
        return False
    by_id[node_id].status = "done"
    for node in nodes:
        if node.status == "active" and node.id != node_id:
            node.status = "pending"
    _activate_ready_nodes(nodes)
    return True


def build_plan_execution_rules(*, dag: bool = False) -> list[str]:
    complete_tool = "complete_plan_step (or update_plan_node for DAG)" if dag else "complete_plan_step"
    unit = "node(s)" if dag else "step above"
    return [
        "Rules:",
        f"- Use tools to complete ONLY the current active {unit}.",
        "- For read-only exploration steps, prefer spawn_subagent(role=explorer) instead of many read_file calls here.",
        "- For implementation steps, prefer spawn_subagent(role=coder) and synthesize the handoff.",
        f"- When the current {unit.rstrip('s')} is done with tools, call {complete_tool} (not finish_task).",
        f"- Do NOT skip {'nodes' if dag else 'steps'} or work on later {'nodes' if dag else 'steps'} early.",
        f"- Call finish_task only after ALL plan {'nodes are' if dag else 'steps are'} complete.",
    ]


def build_linear_plan_user_message(subtasks: list[str]) -> str:
    if not subtasks:
        return ""
    lines = ["Execution plan:"]
    for i, task in enumerate(subtasks, start=1):
        lines.append(f"  {i}. {_sanitize_plan_task(task)}")
    return "\n".join(lines)


def build_dag_plan_user_message(result: PlanResult | None, nodes: list[PlanNode]) -> str:
    if not nodes:
        return ""
    lines = ["Execution plan (DAG):"]
    if result and result.reasoning:
        lines.append(f"Reasoning: {result.reasoning}")
    for node in nodes:
        deps = f" (deps: {', '.join(node.deps)})" if node.deps else ""
        lines.append(f"  - [{node.id}] {_sanitize_plan_task(node.task)}{deps}")
    return "\n".join(lines)


def _sanitize_plan_task(task: str) -> str:
    text = str(task).strip()
    inner = re.search(
        r"\bspawn_subagents?\([^)]*task\s*=\s*['\"]([^'\"]+)['\"][^)]*\)",
        text,
        flags=re.I,
    )
    if inner:
        return inner.group(1).strip()
    text = re.sub(r"\bspawn_subagents?\([^)]*\)", "", text, flags=re.I)
    text = re.sub(r"\s{2,}", " ", text).strip(" ,;")
    if text:
        return text
    return "Complete subtask"


def plan_prompt_section(
    result: PlanResult | None,
    nodes: list[PlanNode],
    *,
    total_steps: int = 0,
) -> str:
    if not nodes:
        return ""
    total = total_steps if total_steps > 0 else len(nodes)
    done = sum(1 for n in nodes if n.status in {"done", "skipped"})
    lines = ["ACTIVE EXECUTION PLAN (DAG — follow strictly):"]
    if result and result.reasoning:
        lines.append(f"Planning reasoning: {result.reasoning}")
    active = active_nodes(nodes)
    if active:
        node = active[0]
        lines.append(f"Current step ({done + 1}/{total}): [{node.id}] {_sanitize_plan_task(node.task)}")
    for node in nodes:
        deps = f" deps={node.deps}" if node.deps else ""
        lines.append(f"  - [{node.status}] {node.id}: {_sanitize_plan_task(node.task)}{deps}")
    lines.extend([""] + build_plan_execution_rules(dag=True))
    return "\n".join(lines) + "\n"


def build_linear_plan_execution_section(
    subtasks: list[str],
    *,
    total_steps: int = 0,
) -> str:
    if not subtasks:
        return ""
    total = total_steps if total_steps > 0 else len(subtasks)
    done = total - len(subtasks)
    current = subtasks[0]
    lines = [
        "ACTIVE EXECUTION PLAN (follow strictly):",
        f"Current step ({done + 1}/{total}): {_sanitize_plan_task(current)}",
        "",
    ]
    lines.extend(build_plan_execution_rules(dag=False))
    if len(subtasks) > 1:
        lines.append("\nRemaining steps after current:")
        for i, task in enumerate(subtasks[1:], start=done + 2):
            lines.append(f"  {i}. {_sanitize_plan_task(task)}")
    return "\n".join(lines) + "\n"


def has_active_plan(subtasks: list[str], plan_nodes: list[PlanNode]) -> bool:
    return bool(subtasks or plan_nodes)


def _extract_json(content: str) -> dict[str, Any] | None:
    stripped = content.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, re.DOTALL)
    if fenced:
        stripped = fenced.group(1)
    try:
        data = json.loads(stripped)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{[\s\S]*\}", stripped)
    if match:
        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
    return None
