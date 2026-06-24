from __future__ import annotations

from typing import Any

from agent.cross_memory import read_memory
from agent.tools.base import Tool, ToolResult


class ReadMemoryTool(Tool):
    name = "read_memory"
    description = "Read cross-session memory from .agent/MEMORY.md (optional section: User, Project, Conventions)."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "section": {
                    "type": "string",
                    "description": "Optional section name",
                },
            },
        }

    def run(self, section: str | None = None, **_: Any) -> ToolResult:
        text = read_memory(section=section)
        if not text:
            return ToolResult(success=True, output="Memory is empty.")
        return ToolResult(success=True, output=text)


class UpdateMemoryTool(Tool):
    name = "update_memory"
    description = "Update cross-session memory in .agent/MEMORY.md (requires approval)."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "Text to save"},
                "section": {
                    "type": "string",
                    "description": "Optional section: User, Project, Conventions",
                },
                "append": {
                    "type": "boolean",
                    "description": "Append instead of replace section",
                    "default": True,
                },
            },
            "required": ["content"],
        }

    def run(
        self,
        content: str,
        section: str | None = None,
        append: bool = True,
        **_: Any,
    ) -> ToolResult:
        from agent.cross_memory import update_memory

        update_memory(content, section=section, append=append)
        return ToolResult(success=True, output="Memory updated.")


class ForgetMemoryTool(Tool):
    name = "forget_memory"
    description = "Clear cross-session memory section or entire MEMORY.md (requires approval)."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "section": {
                    "type": "string",
                    "description": "Optional section to clear; omit to reset entire file",
                },
                "embedding_ref": {
                    "type": "string",
                    "description": "Optional L2 record ref (e.g. rag:path:0) to forget from meta store",
                },
            },
        }

    def run(
        self,
        section: str | None = None,
        embedding_ref: str | None = None,
        **_: Any,
    ) -> ToolResult:
        if embedding_ref:
            from agent.memory_system import meta as meta_store

            if meta_store.forget_record(embedding_ref.strip()):
                return ToolResult(success=True, output=f"Forgot L2 record: {embedding_ref}")
            return ToolResult(success=False, output=f"Record not found: {embedding_ref}")

        from agent.cross_memory import forget_memory

        forget_memory(section=section)
        label = section or "all sections"
        return ToolResult(success=True, output=f"Cleared memory: {label}")


class PinMemoryTool(Tool):
    name = "pin_memory"
    description = "Pin an L2 memory record so it is not decayed (requires approval)."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "embedding_ref": {
                    "type": "string",
                    "description": "L2 record ref, e.g. rag:.agent/MEMORY.md:0",
                },
                "pinned": {
                    "type": "boolean",
                    "description": "True to pin, false to unpin",
                    "default": True,
                },
            },
            "required": ["embedding_ref"],
        }

    def run(self, embedding_ref: str, pinned: bool = True, **_: Any) -> ToolResult:
        from agent.memory_system import meta as meta_store

        ref = embedding_ref.strip()
        meta_store.upsert_record(
            embedding_ref=ref,
            tier="longterm",
            source="manual",
            content=ref,
        )
        if meta_store.pin_record(ref, pinned=pinned):
            state = "pinned" if pinned else "unpinned"
            return ToolResult(success=True, output=f"Memory {state}: {ref}")
        return ToolResult(success=False, output=f"Record not found: {ref}")


class ListProposalsTool(Tool):
    name = "list_proposals"
    description = "List background idle inference proposals from the proposals library."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "description": "Filter: draft, accepted, rejected",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max proposals to return",
                    "default": 10,
                },
            },
        }

    def run(self, status: str | None = None, limit: int = 10, **_: Any) -> ToolResult:
        from agent.memory_system.proposals import list_proposals

        rows = list_proposals(status=status, limit=max(1, min(limit, 50)))
        if not rows:
            return ToolResult(success=True, output="No proposals found.")
        lines = []
        for row in rows:
            steps = row.get("steps") or []
            lines.append(
                f"- [{row['id']}] {row['title']} ({row['status']}, conf={row['confidence']})\n"
                f"  {row['rationale']}\n"
                f"  Steps: {'; '.join(steps[:5])}"
            )
        return ToolResult(success=True, output="\n".join(lines))


class ApplyProposalTool(Tool):
    name = "apply_proposal"
    description = "Mark an idle inference proposal as accepted and return its steps."

    def parameters_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "proposal_id": {"type": "string", "description": "Proposal id from list_proposals"},
            },
            "required": ["proposal_id"],
        }

    def run(self, proposal_id: str, **_: Any) -> ToolResult:
        from agent.memory_system.proposals import get_proposal, update_proposal_status

        proposal = get_proposal(proposal_id.strip())
        if not proposal:
            return ToolResult(success=False, output=f"Proposal not found: {proposal_id}")
        update_proposal_status(proposal_id.strip(), "accepted")
        steps = proposal.get("steps") or []
        body = (
            f"Proposal accepted: {proposal['title']}\n"
            f"Rationale: {proposal['rationale']}\n"
            f"Steps:\n" + "\n".join(f"  {i + 1}. {s}" for i, s in enumerate(steps))
        )
        return ToolResult(success=True, output=body)
