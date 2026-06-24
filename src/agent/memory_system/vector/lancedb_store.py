from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.memory_system.vector.sqlite_store import SqliteVectorStore


class LanceDBVectorStore:
    name = "lancedb"

    def __init__(self) -> None:
        import lancedb

        settings = get_settings()
        persist = settings.resolve_workspace() / ".agent" / "memory" / "lancedb"
        persist.mkdir(parents=True, exist_ok=True)
        self._db = lancedb.connect(str(persist))
        self._table_name = "agent_memory"
        self._fallback = SqliteVectorStore()
        self._persist = persist

    def _table(self):
        names = self._db.table_names()
        if self._table_name not in names:
            return None
        return self._db.open_table(self._table_name)

    def search(
        self,
        query: str,
        *,
        top_k: int = 8,
        collection: str | None = None,
        include_content: bool = False,
    ) -> list[dict[str, Any]]:
        table = self._table()
        if table is None or table.count_rows() == 0:
            return self._fallback.search(
                query, top_k=top_k, collection=collection, include_content=include_content
            )
        from agent.rag.index import _embed_texts

        vec = _embed_texts([query])[0]
        results = table.search(vec).limit(top_k).to_list()
        items: list[dict[str, Any]] = []
        for row in results:
            if collection and row.get("collection") != collection:
                continue
            content = str(row.get("content", ""))
            excerpt = content.replace("\n", " ")
            if len(excerpt) > 200:
                excerpt = excerpt[:197] + "..."
            dist = float(row.get("_distance", 0))
            item: dict[str, Any] = {
                "path": row.get("path", ""),
                "chunk_index": int(row.get("chunk_index", 0)),
                "score": round(max(0.0, 1.0 - dist), 4),
                "excerpt": excerpt,
                "collection": row.get("collection", "workspace"),
            }
            if include_content:
                item["content"] = content
            items.append(item)
        return items[:top_k]

    def stats(self) -> dict[str, int]:
        table = self._table()
        if table is None:
            return {"chunks": 0, "documents": 0}
        count = int(table.count_rows())
        return {"chunks": count, "documents": count}

    def export_snapshot(self, dest_dir: Path) -> list[str]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        if not self._persist.is_dir():
            return self._fallback.export_snapshot(dest_dir)
        dest = dest_dir / "lancedb"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(self._persist, dest)
        return ["lancedb"]

    def import_snapshot(self, src_dir: Path, *, merge: bool = True) -> dict[str, int]:
        src = src_dir / "lancedb"
        if not src.is_dir():
            return self._fallback.import_snapshot(src_dir, merge=merge)
        if self._persist.exists() and not merge:
            shutil.rmtree(self._persist)
        if not self._persist.exists():
            shutil.copytree(src, self._persist)
        return {"imported": 1}
