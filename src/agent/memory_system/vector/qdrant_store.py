from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.memory_system.vector.sqlite_store import SqliteVectorStore


class QdrantVectorStore:
    name = "qdrant"

    def __init__(self) -> None:
        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, VectorParams

        settings = get_settings()
        persist = settings.resolve_workspace() / ".agent" / "memory" / "qdrant"
        persist.mkdir(parents=True, exist_ok=True)
        self._client = QdrantClient(path=str(persist))
        self._collection = "agent_memory"
        if not self._client.collection_exists(self._collection):
            self._client.create_collection(
                collection_name=self._collection,
                vectors_config=VectorParams(size=1536, distance=Distance.COSINE),
            )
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
        info = self._client.get_collection(self._collection)
        if info.points_count == 0:
            return self._fallback.search(
                query, top_k=top_k, collection=collection, include_content=include_content
            )
        from agent.rag.index import _embed_texts

        vec = _embed_texts([query])[0]
        query_filter = None
        if collection:
            from qdrant_client.models import FieldCondition, Filter, MatchValue

            query_filter = Filter(
                must=[FieldCondition(key="collection", match=MatchValue(value=collection))]
            )
        hits = self._client.search(
            collection_name=self._collection,
            query_vector=vec,
            limit=top_k,
            query_filter=query_filter,
        )
        items: list[dict[str, Any]] = []
        for hit in hits:
            payload = hit.payload or {}
            content = str(payload.get("content", ""))
            excerpt = content.replace("\n", " ")
            if len(excerpt) > 200:
                excerpt = excerpt[:197] + "..."
            item: dict[str, Any] = {
                "path": payload.get("path", ""),
                "chunk_index": int(payload.get("chunk_index", 0)),
                "score": round(float(hit.score or 0), 4),
                "excerpt": excerpt,
                "collection": payload.get("collection", "workspace"),
            }
            if include_content:
                item["content"] = content
            items.append(item)
        return items

    def stats(self) -> dict[str, int]:
        info = self._client.get_collection(self._collection)
        count = int(info.points_count or 0)
        return {"chunks": count, "documents": count}

    def export_snapshot(self, dest_dir: Path) -> list[str]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        if not self._persist.is_dir():
            return self._fallback.export_snapshot(dest_dir)
        dest = dest_dir / "qdrant"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(self._persist, dest)
        return ["qdrant"]

    def import_snapshot(self, src_dir: Path, *, merge: bool = True) -> dict[str, int]:
        src = src_dir / "qdrant"
        if not src.is_dir():
            return self._fallback.import_snapshot(src_dir, merge=merge)
        if self._persist.exists() and not merge:
            shutil.rmtree(self._persist)
        if not self._persist.exists():
            shutil.copytree(src, self._persist)
        return {"imported": 1}
