from __future__ import annotations

from typing import Any

from agent.config import get_settings
from agent.llm import LLMClient
from agent.tools.base import Tool, ToolResult


class CollaborativeReasonTool(Tool):
    name = "collaborative_reason"
    description = (
        "Run multi-model collaborative reasoning: a proposer model answers, "
        "a critic model reviews, then the proposer revises."
    )

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "Question or problem"},
                "proposer_model": {"type": "string", "description": "Model for initial answer"},
                "critic_model": {"type": "string", "description": "Model for critique"},
                "rounds": {
                    "type": "integer",
                    "description": "Revision rounds (default 1)",
                },
            },
            "required": ["question"],
        }

    def run(
        self,
        question: str,
        proposer_model: str | None = None,
        critic_model: str | None = None,
        rounds: int = 1,
        **_: Any,
    ) -> ToolResult:
        settings = get_settings()
        proposer = proposer_model or settings.default_model
        critic = critic_model or settings.collaborative_critic_model
        rounds = max(1, min(rounds, 3))

        proposer_client = LLMClient(model=proposer)
        critic_client = LLMClient(model=critic)

        try:
            initial = proposer_client.complete([
                {"role": "system", "content": "Answer thoroughly and precisely."},
                {"role": "user", "content": question},
            ])
        except RuntimeError as exc:
            return ToolResult(success=False, output=str(exc))

        answer = initial["content"]
        sections: list[str] = [f"## Initial answer ({proposer})\n\n{answer}"]

        for round_index in range(1, rounds + 1):
            try:
                critique = critic_client.complete([
                    {
                        "role": "system",
                        "content": "You are a critical reviewer. Find gaps, errors, and improvements.",
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Question: {question}\n\nProposed answer:\n{answer}\n\n"
                            "Provide a concise critique."
                        ),
                    },
                ])
            except RuntimeError as exc:
                return ToolResult(success=False, output=str(exc))

            critique_text = critique["content"]
            sections.append(f"## Critique round {round_index} ({critic})\n\n{critique_text}")

            try:
                revised = proposer_client.complete([
                    {
                        "role": "system",
                        "content": "Revise your answer based on the critique.",
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Original question: {question}\n\n"
                            f"Your answer:\n{answer}\n\n"
                            f"Critique:\n{critique_text}\n\n"
                            "Provide an improved final answer."
                        ),
                    },
                ])
            except RuntimeError as exc:
                return ToolResult(success=False, output=str(exc))

            answer = revised["content"]
            sections.append(f"## Revised answer round {round_index} ({proposer})\n\n{answer}")

        sections.append(f"## Synthesis\n\n{answer}")
        return ToolResult(success=True, output="\n\n".join(sections))
