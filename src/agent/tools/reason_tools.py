from __future__ import annotations

import json
import re
from typing import Any

from agent.config import get_settings
from agent.llm import LLMClient
from agent.tools.base import Tool, ToolResult


class ReasonAlternativesTool(Tool):
    name = "reason_alternatives"
    description = (
        "Generate 2-3 alternative approaches for a decision, score them with a critic model, "
        "and return a ranked recommendation."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "problem": {"type": "string", "description": "Decision or design problem"},
                "num_options": {
                    "type": "integer",
                    "description": "Number of alternatives (2-3)",
                    "default": 3,
                },
                "context": {"type": "string", "description": "Optional background"},
            },
            "required": ["problem"],
        }

    def run(
        self,
        problem: str,
        num_options: int = 3,
        context: str = "",
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        count = max(2, min(int(num_options), 3))
        proposer = LLMClient(model=settings.default_model)
        critic = LLMClient(model=settings.collaborative_critic_model)
        user = problem.strip()
        if context.strip():
            user = f"{user}\n\nContext:\n{context.strip()}"

        try:
            draft = proposer.complete([
                {
                    "role": "system",
                    "content": (
                        f"Propose exactly {count} distinct solution options as JSON: "
                        '{"options":[{"id":"A","summary":"...","pros":"...","cons":"..."}]}'
                    ),
                },
                {"role": "user", "content": user},
            ])
        except RuntimeError as exc:
            return ToolResult(success=False, output=str(exc))

        options = _parse_options(draft["content"], count)
        if not options:
            return ToolResult(success=False, output="Failed to generate alternatives.")

        try:
            scored = critic.complete([
                {
                    "role": "system",
                    "content": (
                        "Score each option 1-10 on feasibility, risk, and cost. "
                        'Return JSON: {"ranked":[{"id":"A","score":8,"rationale":"..."}],'
                        '"recommended":"A"}'
                    ),
                },
                {
                    "role": "user",
                    "content": f"Problem: {problem}\n\nOptions:\n{json.dumps(options, ensure_ascii=False)}",
                },
            ])
        except RuntimeError as exc:
            return ToolResult(success=False, output=str(exc))

        ranking = _parse_ranking(scored["content"])
        lines = ["## Alternatives"]
        for opt in options:
            lines.append(f"- {opt['id']}: {opt['summary']}")
            if opt.get("pros"):
                lines.append(f"  Pros: {opt['pros']}")
            if opt.get("cons"):
                lines.append(f"  Cons: {opt['cons']}")
        if ranking.get("ranked"):
            lines.append("\n## Critic ranking")
            for item in ranking["ranked"]:
                lines.append(
                    f"- {item.get('id')}: score {item.get('score')} — {item.get('rationale', '')}"
                )
        if ranking.get("recommended"):
            lines.append(f"\nRecommended: {ranking['recommended']}")
        return ToolResult(success=True, output="\n".join(lines))


def _parse_options(content: str, count: int) -> list[dict[str, str]]:
    data = _extract_json(content)
    if not data:
        return []
    raw = data.get("options", [])
    if not isinstance(raw, list):
        return []
    options: list[dict[str, str]] = []
    for index, item in enumerate(raw[:count]):
        if not isinstance(item, dict):
            continue
        options.append({
            "id": str(item.get("id", chr(65 + index))),
            "summary": str(item.get("summary", "")),
            "pros": str(item.get("pros", "")),
            "cons": str(item.get("cons", "")),
        })
    return options


def _parse_ranking(content: str) -> dict[str, Any]:
    data = _extract_json(content)
    if not isinstance(data, dict):
        return {}
    return data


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
