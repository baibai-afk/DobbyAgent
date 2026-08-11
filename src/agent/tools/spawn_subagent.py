from __future__ import annotations

from typing import Any

from agent.approval import coder_cli_spawn_warning
from agent.config import get_settings
from agent.memory import TaskMemory
from agent.multi.roles import normalize_role
from agent.multi.runner import SubagentSpec, format_spawn_output, run_subagent, run_subagents_parallel
from agent.tools.base import Tool, ToolResult

_ROLE_ENUM = (
    "explorer | coder | reviewer | planner | general | "
    "retriever | validator | creative | ops"
)


def _needs_coder_cli_approval(role: str) -> bool:
    settings = get_settings()
    if not settings.coder_cli_enabled or normalize_role(role) != "coder":
        return False
    from agent.coder_cli.runner import is_coder_cli_available

    available, _ = is_coder_cli_available()
    return available


def coder_tasks_from_arguments(arguments: dict[str, Any] | None) -> list[dict[str, str]]:
    if not isinstance(arguments, dict):
        return []
    raw_tasks = arguments.get("tasks")
    if not isinstance(raw_tasks, list):
        return []
    preview: list[dict[str, str]] = []
    for item in raw_tasks:
        if not isinstance(item, dict):
            continue
        task = str(item.get("task", "")).strip()
        if not task:
            continue
        role = str(item.get("role", "general"))
        if not _needs_coder_cli_approval(role):
            continue
        preview.append(
            {
                "task": task,
                "role": "coder",
                "context": str(item.get("context") or ""),
                "model": str(item.get("model") or ""),
            }
        )
    return preview


class SpawnSubagentTool(Tool):
    name = "spawn_subagent"
    description = (
        "Delegate a subtask to a specialized subagent with isolated context. "
        "Use this instead of doing exploration or implementation yourself when the subtask is self-contained. "
        "When role=coder and the CLI backend is available, each spawn requires user approval before running. "
        f"Roles: {_ROLE_ENUM}."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "task": {"type": "string", "description": "Subtask description for the subagent"},
                "role": {
                    "type": "string",
                    "description": _ROLE_ENUM,
                    "default": "general",
                },
                "context": {
                    "type": "string",
                    "description": "Brief background for the subagent (paths, key facts)",
                },
                "model": {
                    "type": "string",
                    "description": "Optional model override for the subagent",
                },
            },
            "required": ["task"],
        }

    def run(
        self,
        task: str,
        role: str = "general",
        context: str | None = None,
        model: str | None = None,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        if memory is None:
            return ToolResult(success=False, output="spawn_subagent requires session memory.")

        settings = get_settings()
        if not settings.multi_agent_enabled:
            return ToolResult(success=False, output="Multi-agent spawning is disabled.")

        if _needs_coder_cli_approval(role):
            if settings.require_tool_approval and memory.approval_callback is not None:
                spawn_args = {
                    "task": task,
                    "role": "coder",
                    "context": context or "",
                    "model": model or "",
                }
                decision = memory.approval_callback("spawn_subagent", spawn_args)
                if decision is None:
                    return ToolResult(
                        success=False,
                        output=coder_cli_spawn_warning(task),
                        pending=True,
                    )
                if not decision:
                    return ToolResult(success=False, output="User denied coder subagent spawn.")

        result = run_subagent(
            task=task,
            role=role,
            context=context,
            model=model,
            parent_memory=memory,
            approval_callback=memory.approval_callback,
            ask_user_callback=memory.ask_user_callback,
        )
        if not result.success:
            return ToolResult(success=False, output=result.error or result.summary or "Subagent failed.")
        output = format_spawn_output([result], memory)
        return ToolResult(success=True, output=output)


class SpawnSubagentsTool(Tool):
    name = "spawn_subagents"
    description = (
        "Run multiple independent subtasks in parallel via subagents. "
        "Prefer this over multiple spawn_subagent calls when tasks do not depend on each other "
        "(e.g. research A + research B, or explore + draft). "
        "Each item needs task and optional role/context/model. "
        "Coder roles with CLI available require user approval before each spawn (handled before parallel run)."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "tasks": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "task": {"type": "string"},
                            "role": {"type": "string"},
                            "context": {"type": "string"},
                            "model": {"type": "string"},
                        },
                        "required": ["task"],
                    },
                    "description": "List of subtasks to delegate",
                },
            },
            "required": ["tasks"],
        }

    def run(self, tasks: list[dict[str, Any]], memory: TaskMemory | None = None, **_: Any) -> ToolResult:
        if memory is None:
            return ToolResult(success=False, output="spawn_subagents requires session memory.")

        settings = get_settings()
        if not settings.multi_agent_enabled:
            return ToolResult(success=False, output="Multi-agent spawning is disabled.")

        if not tasks:
            return ToolResult(success=False, output="tasks array is empty.")

        specs = [
            SubagentSpec(
                task=str(item.get("task", "")).strip(),
                role=str(item.get("role", "general")),
                context=item.get("context"),
                model=item.get("model"),
            )
            for item in tasks
            if str(item.get("task", "")).strip()
        ]
        if not specs:
            return ToolResult(success=False, output="No valid tasks in tasks array.")

        coder_specs = [spec for spec in specs if _needs_coder_cli_approval(spec.role)]
        if (
            settings.require_tool_approval
            and memory.approval_callback is not None
            and coder_specs
            and "spawn_subagents_coder" not in (memory.trusted_tools or frozenset())
        ):
            coder_tasks = [
                {
                    "task": spec.task,
                    "role": "coder",
                    "context": spec.context or "",
                    "model": spec.model or "",
                }
                for spec in coder_specs
            ]
            decision = memory.approval_callback(
                "spawn_subagents",
                {"coder_tasks": coder_tasks, "count": len(coder_tasks), "tasks": tasks},
            )
            if decision is None:
                return ToolResult(
                    success=False,
                    output=coder_cli_spawn_warning(coder_specs[0].task),
                    pending=True,
                )
            if not decision:
                return ToolResult(success=False, output="User denied coder subagent spawn.")

        results = run_subagents_parallel(
            specs,
            parent_memory=memory,
            approval_callback=memory.approval_callback,
            ask_user_callback=memory.ask_user_callback,
        )

        all_ok = all(r.success for r in results)
        return ToolResult(success=all_ok, output=format_spawn_output(results, memory))
