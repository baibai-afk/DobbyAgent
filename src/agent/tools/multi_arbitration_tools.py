from __future__ import annotations

import json
from typing import Any

from agent.config import get_settings
from agent.memory import TaskMemory
from agent.multi.arbitration import arbitrate_results, detect_conflicts, format_arbitration_section
from agent.multi.runner import SubagentResult
from agent.tools.base import Tool, ToolResult


class ArbitrateSubagentResultsTool(Tool):
    name = "arbitrate_subagent_results"
    description = (
        "Arbitrate conflicting subagent summaries from a parallel spawn batch. "
        "Provide run_id (from recent spawn) or explicit summaries."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "run_id": {
                    "type": "string",
                    "description": "Spawn batch run_id; uses recent_subagent_run if omitted",
                },
                "summaries": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "role": {"type": "string"},
                            "task": {"type": "string"},
                            "summary": {"type": "string"},
                        },
                        "required": ["summary"],
                    },
                    "description": "Explicit subagent summaries to arbitrate",
                },
            },
        }

    def run(
        self,
        run_id: str | None = None,
        summaries: list[dict[str, Any]] | None = None,
        memory: TaskMemory | None = None,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.multi_agent_arbitration_enabled:
            return ToolResult(
                success=False,
                output="Arbitration is disabled. Set MULTI_AGENT_ARBITRATION_ENABLED=true.",
            )
        if memory is None:
            return ToolResult(success=False, output="arbitrate_subagent_results requires session memory.")

        results: list[SubagentResult] = []
        if summaries:
            for item in summaries:
                results.append(
                    SubagentResult(
                        role=str(item.get("role", "unknown")),
                        task=str(item.get("task", "")),
                        success=True,
                        summary=str(item.get("summary", "")),
                    )
                )
        elif memory.recent_subagent_run:
            recent = memory.recent_subagent_run
            if run_id and recent.get("run_id") != run_id:
                return ToolResult(success=False, output=f"No recent run with run_id={run_id}.")
            for item in recent.get("results", []):
                results.append(
                    SubagentResult(
                        role=str(item.get("role", "unknown")),
                        task=str(item.get("task", "")),
                        success=bool(item.get("success", True)),
                        summary=str(item.get("summary", "")),
                    )
                )
        else:
            return ToolResult(success=False, output="No summaries provided and no recent_subagent_run.")

        if len(results) < 2:
            return ToolResult(success=False, output="Need at least 2 subagent summaries to arbitrate.")

        bus = memory.message_bus
        effective_run_id = run_id or (memory.recent_subagent_run or {}).get("run_id")
        conflicts = detect_conflicts(results, bus)
        arbitration = arbitrate_results(
            results,
            conflicts,
            bus=bus if effective_run_id else None,
        )
        memory.last_arbitration_text = format_arbitration_section(arbitration)
        payload = {
            "consensus": arbitration.consensus,
            "confidence": arbitration.confidence,
            "recommendation": arbitration.recommendation,
            "conflicts": [
                {
                    "claim_a": c.claim_a,
                    "source_a": c.source_a,
                    "claim_b": c.claim_b,
                    "source_b": c.source_b,
                    "severity": c.severity,
                }
                for c in arbitration.conflicts
            ],
        }
        return ToolResult(
            success=True,
            output=json.dumps(payload, ensure_ascii=False, indent=2) + "\n\n" + memory.last_arbitration_text,
        )
