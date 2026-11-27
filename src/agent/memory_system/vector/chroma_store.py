from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.memory_system.vector.sqlite_store import SqliteVectorStore


class ChromaVectorStore:
    name = "chroma"

    def __init__(self) -> None:
        import chromadb

        settings = get_settings()
        persist = settings.resolve_workspace() / ".agent" / "memory" / "chroma"
        persist.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(path=str(persist))
        self._collection = self._client.get_or_create_collection("agent_memory")
        self._fallback = SqliteVectorStore()
        self._persist = persist

    def search(
        self,
        query: str,
        *,
        top_k: int = 8,
        collection: str | None = None,
        include_content: bool = False,
    ) -> list[dict[str, Any]]:
        if self._collection.count() == 0:
            return self._fallback.search(
                query, top_k=top_k, collection=collection, include_content=include_content
            )
        from agent.rag.index import _embed_texts

        vec = _embed_texts([query])[0]
        where = {"collection": collection} if collection else None
        result = self._collection.query(
            query_embeddings=[vec],
            n_results=top_k,
            where=where,
            include=["documents", "metadatas", "distances"],
        )
        items: list[dict[str, Any]] = []
        docs = result.get("documents") or [[]]
        metas = result.get("metadatas") or [[]]
        dists = result.get("distances") or [[]]
        for doc, meta, dist in zip(docs[0], metas[0], dists[0], strict=False):
            score = max(0.0, 1.0 - float(dist))
            excerpt = (doc or "").replace("\n", " ")
            if len(excerpt) > 200:
                excerpt = excerpt[:197] + "..."
            item: dict[str, Any] = {
                "path": (meta or {}).get("path", ""),
                "chunk_index": int((meta or {}).get("chunk_index", 0)),
                "score": round(score, 4),
                "excerpt": excerpt,
                "collection": (meta or {}).get("collection", "workspace"),
            }
            if include_content:
                item["content"] = doc
            items.append(item)
        return items

    def stats(self) -> dict[str, int]:
        return {"chunks": int(self._collection.count()), "documents": int(self._collection.count())}

    def export_snapshot(self, dest_dir: Path) -> list[str]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        if not self._persist.is_dir():
            return self._fallback.export_snapshot(dest_dir)
        dest = dest_dir / "chroma"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(self._persist, dest)
        return ["chroma"]

    def import_snapshot(self, src_dir: Path, *, merge: bool = True) -> dict[str, int]:
        src = src_dir / "chroma"
        if not src.is_dir():
            return self._fallback.import_snapshot(src_dir, merge=merge)
        if self._persist.exists() and not merge:
            shutil.rmtree(self._persist)
        if not self._persist.exists():
            shutil.copytree(src, self._persist)
        return {"imported": 1}
