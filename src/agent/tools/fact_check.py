from __future__ import annotations

import json
import re
from typing import Any

from agent.config import get_settings
from agent.llm import LLMClient
from agent.tools.base import Tool, ToolResult
from agent.web.search import search_web


class FactCheckTool(Tool):
    name = "fact_check"
    description = (
        "Verify factual claims using web search and return supported/unsupported/uncertain verdicts."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "claims": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Statements to verify",
                },
                "max_sources": {
                    "type": "integer",
                    "description": "Max search results per claim",
                    "default": 3,
                },
            },
            "required": ["claims"],
        }

    def run(
        self,
        claims: list[str],
        max_sources: int = 3,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        if not settings.web_search_enabled:
            return ToolResult(success=False, output="Web search is disabled.")
        if not claims:
            return ToolResult(success=False, output="No claims provided.")

        limit = max(1, min(int(max_sources), 5))
        evidence_blocks: list[str] = []
        for claim in claims[:8]:
            claim = str(claim).strip()
            if not claim:
                continue
            try:
                results = search_web(
                    claim,
                    max_results=limit,
                    backends=settings.web_search_backends,
                    timeout=settings.web_search_timeout,
                    retries=settings.web_search_retries,
                    region=settings.web_search_region,
                )
            except RuntimeError as exc:
                evidence_blocks.append(f"Claim: {claim}\nSearch error: {exc}")
                continue
            lines = [f"Claim: {claim}", "Sources:"]
            if not results:
                lines.append("(no search results)")
            for item in results:
                lines.append(f"- {item.get('title', '')} | {item.get('url', '')}")
                snippet = str(item.get("snippet", "")).strip()
                if snippet:
                    lines.append(f"  {snippet[:300]}")
            evidence_blocks.append("\n".join(lines))

        if not evidence_blocks:
            return ToolResult(success=False, output="No verifiable claims.")

        try:
            client = LLMClient(model=settings.default_model)
            response = client.complete([
                {
                    "role": "system",
                    "content": (
                        "You are a fact checker. For each claim, return JSON only: "
                        '{"results":[{"claim":"...","verdict":"supported|unsupported|uncertain",'
                        '"sources":["url"], "note":"..."}]}'
                    ),
                },
                {"role": "user", "content": "\n\n".join(evidence_blocks)},
            ])
        except RuntimeError as exc:
            return ToolResult(success=False, output=str(exc))

        parsed = _extract_json(response["content"])
        if not parsed:
            return ToolResult(success=True, output=response["content"])

        lines = ["## Fact check results"]
        for item in parsed.get("results", []):
            if not isinstance(item, dict):
                continue
            lines.append(
                f"- {item.get('claim')}: **{item.get('verdict', 'uncertain')}**"
                f" — {item.get('note', '')}"
            )
            sources = item.get("sources") or []
            for source in sources[:3]:
                lines.append(f"  source: {source}")
        return ToolResult(success=True, output="\n".join(lines) or response["content"])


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
