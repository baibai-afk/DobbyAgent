from __future__ import annotations

from typing import Any

from agent.config import get_settings
from agent.cross_memory import recall_cross_memory
from agent.memory import TaskMemory
from agent.memory_system import meta as meta_store
from agent.memory_system.session_ops import search_session_ops
from agent.memory_system.tiers import MemoryRecord, MemoryTier, RecallRequest, RecallResult
from agent.memory_system.vector.factory import get_vector_store


class MemoryOrchestrator:
    def recall(self, request: RecallRequest) -> RecallResult:
        settings = get_settings()
        result = RecallResult()

        if request.session_id:
            result.l1 = self._recall_l1(request)

        if self._l2_enabled(settings) and request.include_l2:
            result.l2 = self._recall_l2(request)

        return result

    def _l2_enabled(self, settings: Any) -> bool:
        return (
            settings.memory_tiered_recall_enabled
            or settings.memory_auto_recall
            or settings.rag_auto_recall
            or settings.lessons_auto_recall
        )

    def _recall_l1(self, request: RecallRequest) -> list[MemoryRecord]:
        settings = get_settings()
        if not settings.memory_tiered_recall_enabled or not request.session_id:
            return []
        hits = search_session_ops(
            request.query,
            session_id=request.session_id or "",
            top_k=request.l1_top_k,
        )
        records: list[MemoryRecord] = []
        for hit in hits:
            records.append(
                MemoryRecord(
                    id=f"l1:{hit['step']}:{hit['tool_name']}",
                    tier=MemoryTier.SESSION,
                    source="session_op",
                    content=f"[step {hit['step']}] {hit['tool_name']}: {hit['result_excerpt']}",
                    score=float(hit.get("score", 0)),
                    metadata=hit,
                )
            )
        return records

    def _recall_l2(self, request: RecallRequest) -> list[MemoryRecord]:
        settings = get_settings()
        records: list[MemoryRecord] = []
        l2_budget = request.l2_top_k

        if settings.cross_memory_enabled and (
            settings.memory_auto_recall or settings.memory_tiered_recall_enabled
        ):
            mem_text = recall_cross_memory(request.query)
            if mem_text:
                records.append(
                    MemoryRecord(
                        id="l2:cross_memory",
                        tier=MemoryTier.LONG_TERM,
                        source="cross_memory",
                        content=mem_text,
                        score=1.0,
                    )
                )

        if settings.rag_enabled and (
            settings.rag_auto_recall or settings.memory_tiered_recall_enabled
        ):
            try:
                store = get_vector_store()
                hits = store.search(request.query, top_k=l2_budget)
                record_ids: list[str] = []
                for hit in hits:
                    ref = f"rag:{hit.get('path')}:{hit.get('chunk_index', 0)}"
                    meta = meta_store.get_record_by_ref(ref)
                    rid = meta["id"] if meta else ref
                    record_ids.append(rid if meta else "")
                    records.append(
                        MemoryRecord(
                            id=rid or ref,
                            tier=MemoryTier.LONG_TERM,
                            source="rag",
                            content=f"{hit.get('path')} (score {hit.get('score')}): {hit.get('excerpt', '')}",
                            score=float(hit.get("score", 0)),
                            metadata=hit,
                        )
                    )
                expand_k = settings.memory_link_expand_k
                if expand_k > 0 and record_ids:
                    linked = meta_store.expand_linked(
                        [r for r in record_ids if r],
                        max_expand=expand_k,
                    )
                    for row in linked:
                        records.append(
                            MemoryRecord(
                                id=row["id"],
                                tier=MemoryTier.LONG_TERM,
                                source=row.get("source", "linked"),
                                content=row.get("content", "")[:300],
                                score=0.5,
                                metadata={"linked": True},
                            )
                        )
            except OSError:
                pass

        if settings.lessons_enabled and (
            settings.lessons_auto_recall or settings.memory_tiered_recall_enabled
        ):
            from agent.reasoning.lessons import lessons_summary

            lesson_text = lessons_summary(request.query, max_chars=400)
            if lesson_text:
                records.append(
                    MemoryRecord(
                        id="l2:lessons",
                        tier=MemoryTier.LONG_TERM,
                        source="lessons",
                        content=lesson_text,
                        score=0.8,
                    )
                )

        records.sort(key=lambda r: r.score, reverse=True)
        return records[:l2_budget + settings.memory_link_expand_k]


def build_tiered_recall_text(
    *,
    goal: str,
    memory: TaskMemory,
    include_l2: bool = True,
) -> str:
    settings = get_settings()
    if not (
        settings.memory_tiered_recall_enabled
        or settings.memory_auto_recall
        or settings.rag_auto_recall
        or settings.lessons_auto_recall
    ):
        return ""

    orchestrator = MemoryOrchestrator()
    l1_chars = max(100, settings.memory_recall_max_chars // 3)
    l2_chars = settings.memory_recall_max_chars - l1_chars

    request = RecallRequest(
        query=goal,
        session_id=memory.session_id,
        run_id=memory.trace_run_id,
        l1_top_k=settings.memory_l1_top_k,
        l2_top_k=settings.memory_l2_top_k,
        max_chars=settings.memory_recall_max_chars,
        include_l2=include_l2,
    )
    result = orchestrator.recall(request)
    parts: list[str] = []

    if result.l1:
        lines = ["Recalled session operations:"]
        used = len(lines[0])
        for rec in result.l1:
            line = f"- {rec.content}"
            if used + len(line) + 1 > l1_chars:
                break
            lines.append(line)
            used += len(line) + 1
        if len(lines) > 1:
            parts.append("\n".join(lines))

    if result.l2:
        lines = ["Recalled long-term memory:"]
        used = len(lines[0])
        for rec in result.l2:
            line = f"- [{rec.source}] {rec.content}"
            if used + len(line) + 1 > l2_chars:
                break
            lines.append(line)
            used += len(line) + 1
        if len(lines) > 1:
            parts.append("\n".join(lines))

    if not parts:
        return ""
    text = "\n\n".join(parts)
    limit = settings.memory_recall_max_chars
    if len(text) <= limit:
        return text
    return text[: limit - 20].rstrip() + "\n...(truncated)"
