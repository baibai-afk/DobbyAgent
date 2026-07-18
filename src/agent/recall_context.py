from __future__ import annotations

import sqlite3

from agent.config import get_settings
from agent.cross_memory import recall_cross_memory
from agent.memory import TaskMemory


def build_recall_context(*, goal: str, memory: TaskMemory, include_l2: bool = True) -> str:
    settings = get_settings()
    if settings.memory_tiered_recall_enabled:
        from agent.memory_system.orchestrator import build_tiered_recall_text

        return build_tiered_recall_text(goal=goal, memory=memory, include_l2=include_l2)
    if not include_l2:
        return ""
    return _build_flat_recall_context(goal=goal, memory=memory)


def _build_flat_recall_context(*, goal: str, memory: TaskMemory) -> str:
    settings = get_settings()
    parts: list[str] = []
    limit = settings.memory_recall_max_chars
    used = 0

    if settings.cross_memory_enabled and settings.memory_auto_recall:
        mem_text = recall_cross_memory(goal)
        if mem_text:
            block = f"Recalled memory:\n{mem_text}"
            parts.append(block)
            used += len(block)

    if settings.rag_enabled and settings.rag_auto_recall and used < limit:
        rag_text = _recall_rag(goal, max_chars=limit - used)
        if rag_text:
            parts.append(rag_text)
            used += len(rag_text)

    if settings.lessons_enabled and settings.lessons_auto_recall and used < limit:
        from agent.reasoning.lessons import lessons_summary

        lesson_text = lessons_summary(goal, max_chars=limit - used)
        if lesson_text:
            block = f"Recalled lessons:\n{lesson_text}"
            parts.append(block)
            used += len(block)

    if not parts:
        return ""
    text = "\n\n".join(parts)
    if len(text) <= limit:
        return text
    return text[: limit - 20].rstrip() + "\n...(truncated)"


def _recall_rag(goal: str, *, max_chars: int) -> str:
    from agent.memory_system.vector.factory import get_vector_store

    try:
        store = get_vector_store()
        results = store.search(goal, top_k=4)
    except (OSError, sqlite3.OperationalError):
        return ""
    if not results:
        return ""
    lines = ["Recalled documents:"]
    for item in results:
        lines.append(f"- {item['path']} (score {item['score']}): {item['excerpt']}")
    text = "\n".join(lines)
    if len(text) > max_chars:
        return text[: max_chars - 20].rstrip() + "\n...(truncated)"
    return text
