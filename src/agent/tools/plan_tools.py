from __future__ import annotations

from typing import Any

from agent.memory import TaskMemory
from agent.reasoning.plan import _activate_ready_nodes, active_nodes, mark_node_done
from agent.tools.base import Tool, ToolResult


class UpdatePlanNodeTool(Tool):
    name = "update_plan_node"
    description = "Mark a DAG plan node as done or skipped to advance the execution plan."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "node_id": {"type": "string", "description": "Plan node id, e.g. n1"},
                "status": {
                    "type": "string",
                    "enum": ["done", "skipped"],
                    "description": "New status for the node",
                },
            },
            "required": ["node_id", "status"],
        }

    def run(
        self,
        node_id: str,
        status: str = "done",
        *,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        if memory is None or not memory.plan_nodes:
            return ToolResult(success=False, output="No DAG plan is active.")
        if status == "skipped":
            for node in memory.plan_nodes:
                if node.id == node_id:
                    node.status = "skipped"
                    _activate_ready_nodes(memory.plan_nodes)
                    return ToolResult(success=True, output=f"Node {node_id} skipped.")
            return ToolResult(success=False, output=f"Unknown node: {node_id}")
        if mark_node_done(memory.plan_nodes, node_id):
            return ToolResult(success=True, output=f"Node {node_id} marked done.")
        return ToolResult(success=False, output=f"Unknown node: {node_id}")


class CompletePlanStepTool(Tool):
    name = "complete_plan_step"
    description = (
        "Mark the CURRENT plan step as complete and advance to the next step. "
        "Call only after completing the current step's work with tools. "
        "Provide a brief summary of what was done in this step."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "summary": {
                    "type": "string",
                    "description": "Brief summary of what was accomplished in this plan step",
                },
            },
            "required": ["summary"],
        }

    def run(
        self,
        summary: str,
        *,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        if memory is None:
            return ToolResult(success=False, output="No active session.")
        if not memory.subtasks and not memory.plan_nodes:
            return ToolResult(success=False, output="No execution plan is active.")
        if memory.plan_nodes:
            active = active_nodes(memory.plan_nodes)
            if not active:
                return ToolResult(success=False, output="No active plan node to complete.")
            node_id = active[0].id
            if not mark_node_done(memory.plan_nodes, node_id):
                return ToolResult(success=False, output=f"Could not complete node {node_id}.")
            from agent.reasoning.plan import nodes_to_subtasks

            memory.subtasks = nodes_to_subtasks(memory.plan_nodes)
            return ToolResult(
                success=True,
                output=f"Plan step {node_id} complete: {summary.strip()}",
            )
        if memory.subtasks:
            completed = memory.subtasks[0]
            memory.subtasks = memory.subtasks[1:]
            return ToolResult(
                success=True,
                output=f"Plan step complete ({completed}): {summary.strip()}",
            )
        return ToolResult(success=False, output="No plan step to complete.")
