from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from agent.memory_system.meta import apply_decay_to_results, record_access
from agent.rag import index as rag_index


class SqliteVectorStore:
    name = "sqlite"

    def search(
        self,
        query: str,
        *,
        top_k: int = 8,
        collection: str | None = None,
        include_content: bool = False,
        apply_decay: bool = True,
    ) -> list[dict[str, Any]]:
        results = rag_index.semantic_search(
            query,
            top_k=top_k * 2 if apply_decay else top_k,
            collection=collection,
            include_content=include_content,
        )
        if not apply_decay:
            return results[:top_k]
        scored = apply_decay_to_results(results)
        for item in scored[:top_k]:
            ref = _embedding_ref(item)
            if ref:
                record_access(ref)
        return scored[:top_k]

    def stats(self) -> dict[str, int]:
        return rag_index.index_stats()

    def export_snapshot(self, dest_dir: Path) -> list[str]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        src = rag_index.index_path()
        if not src.is_file():
            return []
        dest = dest_dir / "index.sqlite"
        shutil.copy2(src, dest)
        return ["index.sqlite"]

    def import_snapshot(self, src_dir: Path, *, merge: bool = True) -> dict[str, int]:
        src = src_dir / "index.sqlite"
        if not src.is_file():
            return {"imported": 0}
        dest = rag_index.index_path()
        dest.parent.mkdir(parents=True, exist_ok=True)
        if merge and dest.is_file():
            return _merge_sqlite_index(dest, src)
        shutil.copy2(src, dest)
        return {"imported": 1}


def _embedding_ref(item: dict[str, Any]) -> str:
    path = item.get("path")
    if not path:
        return ""
    chunk = item.get("chunk_index", 0)
    return f"rag:{path}:{chunk}"


def _merge_sqlite_index(dest: Path, src: Path) -> dict[str, int]:
    import sqlite3

    conn_dest = sqlite3.connect(dest, timeout=30)
    conn_src = sqlite3.connect(src, timeout=30)
    try:
        rows = conn_src.execute(
            "SELECT path, chunk_index, content, embedding, collection, content_hash FROM chunks"
        ).fetchall()
        merged = 0
        for row in rows:
            conn_dest.execute(
                """
                DELETE FROM chunks WHERE path = ? AND chunk_index = ?
                """,
                (row[0], row[1]),
            )
            conn_dest.execute(
                """
                INSERT INTO chunks (path, chunk_index, content, embedding, collection, content_hash)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                row,
            )
            merged += 1
        doc_rows = conn_src.execute(
            "SELECT path, collection, content_hash, mtime, indexed_at, stale FROM documents"
        ).fetchall()
        for row in doc_rows:
            conn_dest.execute(
                """
                INSERT INTO documents (path, collection, content_hash, mtime, indexed_at, stale)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    collection=excluded.collection,
                    content_hash=excluded.content_hash,
                    mtime=excluded.mtime,
                    indexed_at=excluded.indexed_at,
                    stale=excluded.stale
                """,
                row,
            )
        conn_dest.commit()
        return {"imported": merged}
    finally:
        conn_dest.close()
        conn_src.close()
