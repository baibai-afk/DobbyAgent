from __future__ import annotations

from typing import Any

from agent.memory import TaskMemory
from agent.reasoning.plan import _activate_ready_nodes, mark_node_done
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
