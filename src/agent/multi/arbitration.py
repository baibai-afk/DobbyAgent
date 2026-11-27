from __future__ import annotations

import json
import re
from dataclasses import dataclass

from agent.config import get_settings
from agent.llm import LLMClient
from agent.multi.bus import AgentMessageBus
from agent.multi.runner import SubagentResult


@dataclass
class ConflictItem:
    claim_a: str
    source_a: str
    claim_b: str
    source_b: str
    severity: str


@dataclass
class ArbitrationResult:
    consensus: str
    conflicts: list[ConflictItem]
    recommendation: str
    confidence: float

    def to_text(self) -> str:
        lines = [
            f"Consensus: {self.consensus}",
            f"Confidence: {self.confidence:.2f}",
            f"Recommendation: {self.recommendation}",
        ]
        if self.conflicts:
            lines.append("Conflicts:")
            for item in self.conflicts:
                lines.append(
                    f"  [{item.severity}] {item.source_a}: {item.claim_a} vs {item.source_b}: {item.claim_b}"
                )
        return "\n".join(lines)


_NEGATION_PAIRS = (
    ("is ", "is not "),
    ("can ", "cannot "),
    ("should ", "should not "),
    ("有", "没有"),
    ("是", "不是"),
)


def _source_label(result: SubagentResult) -> str:
    return f"{result.role}:{result.task[:40]}"


def detect_conflicts(
    results: list[SubagentResult],
    bus: AgentMessageBus | None = None,
) -> list[ConflictItem]:
    if len(results) < 2:
        return []
    conflicts: list[ConflictItem] = []
    summaries = [(r, r.summary.strip()) for r in results if r.summary.strip()]
    for i, (a, text_a) in enumerate(summaries):
        for b, text_b in summaries[i + 1 :]:
            if text_a == text_b:
                continue
            found = False
            lower_a = text_a.lower()
            lower_b = text_b.lower()
            for pos, neg in _NEGATION_PAIRS:
                if (pos in lower_a and neg in lower_b) or (neg in lower_a and pos in lower_b):
                    conflicts.append(
                        ConflictItem(
                            claim_a=text_a[:200],
                            source_a=_source_label(a),
                            claim_b=text_b[:200],
                            source_b=_source_label(b),
                            severity="high",
                        )
                    )
                    found = True
                    break
            if not found:
                nums_a = set(re.findall(r"\b\d+(?:\.\d+)?\b", text_a))
                nums_b = set(re.findall(r"\b\d+(?:\.\d+)?\b", text_b))
                if nums_a and nums_b and nums_a != nums_b and len(nums_a & nums_b) == 0:
                    conflicts.append(
                        ConflictItem(
                            claim_a=text_a[:200],
                            source_a=_source_label(a),
                            claim_b=text_b[:200],
                            source_b=_source_label(b),
                            severity="low",
                        )
                    )
    if bus is not None and len(conflicts) == 0 and len(summaries) >= 2:
        snapshot = bus.snapshot_for_parent()
        if "conflict" in snapshot.lower() or "disagree" in snapshot.lower():
            a, text_a = summaries[0]
            b, text_b = summaries[1]
            conflicts.append(
                ConflictItem(
                    claim_a=text_a[:200],
                    source_a=_source_label(a),
                    claim_b=text_b[:200],
                    source_b=_source_label(b),
                    severity="low",
                )
            )
    return conflicts


def arbitrate_results(
    results: list[SubagentResult],
    conflicts: list[ConflictItem],
    *,
    model: str | None = None,
    bus: AgentMessageBus | None = None,
) -> ArbitrationResult:
    settings = get_settings()
    arbitrator = model or settings.multi_agent_arbitrator_model or settings.default_model
    summaries = "\n\n".join(
        f"[{_source_label(r)}]\n{r.summary}" for r in results if r.summary.strip()
    )
    conflict_text = "\n".join(
        f"- {c.source_a} vs {c.source_b}: {c.claim_a[:80]} / {c.claim_b[:80]}"
        for c in conflicts
    ) or "(none detected heuristically)"
    bus_text = bus.snapshot_for_parent() if bus else "(no bus)"

    prompt = f"""Compare subagent results and produce JSON only:
{{
  "consensus": "single best-supported summary",
  "conflicts": [{{"claim_a":"","source_a":"","claim_b":"","source_b":"","severity":"low|high"}}],
  "recommendation": "what the parent agent should do next",
  "confidence": 0.0
}}

Subagent summaries:
{summaries}

Heuristic conflicts:
{conflict_text}

Message bus:
{bus_text}
"""

    client = LLMClient(model=arbitrator)
    try:
        response = client.complete([
            {"role": "system", "content": "You arbitrate multi-agent results. Reply with valid JSON only."},
            {"role": "user", "content": prompt},
        ])
        raw = response["content"].strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        data = json.loads(raw)
    except Exception as exc:  # noqa: BLE001 - surfaced to caller
        return ArbitrationResult(
            consensus="Arbitration failed; review subagent summaries manually.",
            conflicts=conflicts,
            recommendation=str(exc),
            confidence=0.0,
        )

    parsed_conflicts: list[ConflictItem] = []
    for item in data.get("conflicts") or []:
        parsed_conflicts.append(
            ConflictItem(
                claim_a=str(item.get("claim_a", "")),
                source_a=str(item.get("source_a", "")),
                claim_b=str(item.get("claim_b", "")),
                source_b=str(item.get("source_b", "")),
                severity=str(item.get("severity", "low")),
            )
        )
    if not parsed_conflicts:
        parsed_conflicts = conflicts

    confidence = float(data.get("confidence", 0.5))
    recommendation = str(data.get("recommendation", ""))
    if confidence < settings.multi_agent_arbitration_min_confidence:
        recommendation = (
            f"{recommendation} Confidence below threshold "
            f"({confidence:.2f} < {settings.multi_agent_arbitration_min_confidence}); "
            "consider re-running subagents or ask_user."
        ).strip()

    return ArbitrationResult(
        consensus=str(data.get("consensus", "")),
        conflicts=parsed_conflicts,
        recommendation=recommendation,
        confidence=confidence,
    )


def format_arbitration_section(result: ArbitrationResult) -> str:
    return f"--- Arbitration ---\n{result.to_text()}"
