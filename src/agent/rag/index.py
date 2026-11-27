from __future__ import annotations

import hashlib
import logging
import math
import re
import sqlite3
import struct
import time
from pathlib import Path
from typing import Any

from agent.config import get_settings

logger = logging.getLogger(__name__)

_INDEX_SUFFIXES = {
    ".md", ".py", ".txt", ".json", ".yaml", ".yml", ".toml", ".rs", ".go", ".ts", ".tsx", ".js",
    ".pdf", ".docx", ".xlsx", ".html", ".htm", ".csv",
}
_SKIP_DIR_NAMES = {".git", ".venv", "node_modules", "__pycache__"}
_AGENT_SKIP_SUBDIRS = {"rag", "schedules", "runs", "templates", "inbox", "backups", "skills"}


def index_path() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "rag" / "index.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(index_path(), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            path TEXT NOT NULL,
            chunk_index INTEGER NOT NULL,
            content TEXT NOT NULL,
            embedding BLOB,
            collection TEXT,
            content_hash TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS documents (
            path TEXT PRIMARY KEY,
            collection TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            mtime REAL NOT NULL,
            indexed_at REAL NOT NULL,
            stale INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    _migrate_schema(conn)
    return conn


def _migrate_schema(conn: sqlite3.Connection) -> None:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(chunks)")}
    if "collection" not in cols:
        conn.execute("ALTER TABLE chunks ADD COLUMN collection TEXT")
    if "content_hash" not in cols:
        conn.execute("ALTER TABLE chunks ADD COLUMN content_hash TEXT")
    conn.execute(
        "UPDATE chunks SET collection = COALESCE(collection, 'workspace') WHERE collection IS NULL"
    )


def _chunk_text(text: str, size: int = 800, overlap: int = 0) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    step = max(size - overlap, 1)
    chunks: list[str] = []
    start = 0
    while start < len(text):
        chunks.append(text[start : start + size])
        if start + size >= len(text):
            break
        start += step
    return chunks


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _infer_collection(rel_path: str, explicit: str | None = None) -> str:
    if explicit:
        return explicit
    normalized = rel_path.replace("\\", "/")
    if normalized.startswith(".agent/kb/"):
        parts = normalized.split("/")
        if len(parts) >= 3:
            return parts[2]
    return "workspace"


def _should_skip_path(path: Path, root: Path) -> bool:
    try:
        rel_parts = path.relative_to(root).parts
    except ValueError:
        return True
    for part in rel_parts:
        if part in _SKIP_DIR_NAMES:
            return True
    if ".agent" in rel_parts:
        idx = rel_parts.index(".agent")
        rest = rel_parts[idx + 1 :]
        if not rest:
            return True
        if rest[0] == "kb":
            return False
        if rest[0] == "MEMORY.md":
            return False
        if rest[0] in _AGENT_SKIP_SUBDIRS:
            return True
        return True
    return False


def _iter_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() not in _INDEX_SUFFIXES:
            continue
        if _should_skip_path(path, root):
            continue
        try:
            if path.stat().st_size > 500_000:
                continue
        except OSError:
            continue
        files.append(path)
    return files


def _embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    settings = get_settings()
    model = settings.rag_embedding_model
    try:
        import litellm

        response = litellm.embedding(model=model, input=texts)
        data = response.data if hasattr(response, "data") else response["data"]
        return [list(item.embedding if hasattr(item, "embedding") else item["embedding"]) for item in data]
    except Exception:  # noqa: BLE001 - surfaced to caller
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * 64
            for token in re.findall(r"\w+", text.lower()):
                vec[hash(token) % 64] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors


def _pack_embedding(values: list[float]) -> bytes:
    return struct.pack(f"{len(values)}f", *values)


def _unpack_embedding(blob: bytes) -> list[float]:
    count = len(blob) // 4
    return list(struct.unpack(f"{count}f", blob))


def _cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(x * x for x in b)) or 1.0
    return dot / (na * nb)


_BINARY_DOC_SUFFIXES = {".pdf", ".docx", ".xlsx", ".xls", ".html", ".htm"}


def _read_indexable_text(file_path: Path) -> str | None:
    suffix = file_path.suffix.lower()
    if suffix in _BINARY_DOC_SUFFIXES:
        try:
            from agent.ingest.parsers import parse_document

            return parse_document(file_path, max_chars=500_000).text
        except Exception:
            logger.debug("document parser failed for %s; skipping", file_path, exc_info=True)
            return None
    try:
        return file_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _resolve_workspace_path(path: str | Path) -> tuple[Path, str]:
    settings = get_settings()
    root = settings.resolve_workspace().resolve()
    file_path = Path(path)
    if not file_path.is_absolute():
        file_path = (root / file_path).resolve()
    rel = str(file_path.relative_to(root))
    return file_path, rel


def _upsert_document_index(
    conn: sqlite3.Connection,
    *,
    rel: str,
    collection: str,
    content_hash: str,
    mtime: float,
    chunks: list[str],
    vectors: list[list[float]],
) -> int:
    now = time.time()
    conn.execute("DELETE FROM chunks WHERE path = ?", (rel,))
    for idx, (chunk, vector) in enumerate(zip(chunks, vectors, strict=False)):
        conn.execute(
            """
            INSERT INTO chunks (path, chunk_index, content, embedding, collection, content_hash)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (rel, idx, chunk, _pack_embedding(vector), collection, content_hash),
        )
    conn.execute(
        """
        INSERT INTO documents (path, collection, content_hash, mtime, indexed_at, stale)
        VALUES (?, ?, ?, ?, ?, 0)
        ON CONFLICT(path) DO UPDATE SET
            collection=excluded.collection,
            content_hash=excluded.content_hash,
            mtime=excluded.mtime,
            indexed_at=excluded.indexed_at,
            stale=0
        """,
        (rel, collection, content_hash, mtime, now),
    )
    return len(chunks)


def index_file(path: str | Path, *, collection: str | None = None) -> dict[str, int]:
    settings = get_settings()
    file_path, rel = _resolve_workspace_path(path)
    if not file_path.is_file():
        return {"files": 0, "chunks": 0}

    text = _read_indexable_text(file_path)
    if not text or not text.strip():
        return {"files": 0, "chunks": 0}

    coll = _infer_collection(rel, collection)
    digest = _content_hash(text)
    mtime = file_path.stat().st_mtime
    chunks = _chunk_text(text, settings.rag_chunk_chars, settings.kb_chunk_overlap)
    if not chunks:
        return {"files": 0, "chunks": 0}

    vectors = _embed_texts(chunks)
    conn = _connect()
    count = _upsert_document_index(
        conn, rel=rel, collection=coll, content_hash=digest, mtime=mtime, chunks=chunks, vectors=vectors
    )
    conn.commit()
    conn.close()
    return {"files": 1, "chunks": count}


def delete_indexed_document(rel_path: str) -> None:
    conn = _connect()
    conn.execute("DELETE FROM chunks WHERE path = ?", (rel_path,))
    conn.execute("DELETE FROM documents WHERE path = ?", (rel_path,))
    conn.commit()
    conn.close()


def index_workspace(*, full: bool = False) -> dict[str, int]:
    settings = get_settings()
    if settings.kb_enabled and settings.kb_incremental_enabled and not full:
        result = sync_index()
        return {
            "files": result["added"] + result["updated"],
            "chunks": index_stats()["chunks"],
            **result,
        }

    root = settings.resolve_workspace()
    conn = _connect()
    conn.execute("DELETE FROM chunks")
    conn.execute("DELETE FROM documents")
    indexed_files = 0
    indexed_chunks = 0

    for file_path in _iter_files(root):
        text = _read_indexable_text(file_path)
        if not text:
            continue
        rel = str(file_path.relative_to(root))
        coll = _infer_collection(rel)
        digest = _content_hash(text)
        mtime = file_path.stat().st_mtime
        chunks = _chunk_text(text, settings.rag_chunk_chars, settings.kb_chunk_overlap)
        if not chunks:
            continue
        vectors = _embed_texts(chunks)
        indexed_chunks += _upsert_document_index(
            conn,
            rel=rel,
            collection=coll,
            content_hash=digest,
            mtime=mtime,
            chunks=chunks,
            vectors=vectors,
        )
        indexed_files += 1

    conn.commit()
    conn.close()
    return {"files": indexed_files, "chunks": indexed_chunks}


def sync_index(collections: list[str] | None = None) -> dict[str, int]:
    settings = get_settings()
    root = settings.resolve_workspace()
    stats = {"added": 0, "updated": 0, "skipped": 0, "stale": 0}
    seen_paths: set[str] = set()

    conn = _connect()
    for file_path in _iter_files(root):
        rel = str(file_path.relative_to(root))
        coll = _infer_collection(rel)
        if collections and coll not in collections:
            continue
        seen_paths.add(rel)

        text = _read_indexable_text(file_path)
        if not text or not text.strip():
            continue
        digest = _content_hash(text)
        mtime = file_path.stat().st_mtime
        row = conn.execute("SELECT content_hash, mtime FROM documents WHERE path = ?", (rel,)).fetchone()
        if row and row["content_hash"] == digest and float(row["mtime"]) == mtime:
            conn.execute("UPDATE documents SET stale = 0 WHERE path = ?", (rel,))
            stats["skipped"] += 1
            continue

        chunks = _chunk_text(text, settings.rag_chunk_chars, settings.kb_chunk_overlap)
        if not chunks:
            continue
        vectors = _embed_texts(chunks)
        _upsert_document_index(
            conn,
            rel=rel,
            collection=coll,
            content_hash=digest,
            mtime=mtime,
            chunks=chunks,
            vectors=vectors,
        )
        if row:
            stats["updated"] += 1
        else:
            stats["added"] += 1

    rows = conn.execute("SELECT path FROM documents").fetchall()
    for row in rows:
        rel = row["path"]
        doc_coll = conn.execute("SELECT collection FROM documents WHERE path = ?", (rel,)).fetchone()
        coll_name = doc_coll["collection"] if doc_coll else "workspace"
        if collections and coll_name not in collections:
            continue
        if rel not in seen_paths:
            conn.execute("UPDATE documents SET stale = 1 WHERE path = ?", (rel,))
            conn.execute("DELETE FROM chunks WHERE path = ?", (rel,))
            stats["stale"] += 1

    conn.commit()
    conn.close()
    return stats


def list_documents(collection: str | None = None) -> list[dict[str, Any]]:
    conn = _connect()
    if collection:
        rows = conn.execute(
            "SELECT path, collection, content_hash, mtime, indexed_at, stale FROM documents WHERE collection = ? ORDER BY path",
            (collection,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT path, collection, content_hash, mtime, indexed_at, stale FROM documents ORDER BY collection, path"
        ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def list_collections() -> list[dict[str, Any]]:
    conn = _connect()
    rows = conn.execute(
        """
        SELECT collection, COUNT(*) AS doc_count,
               SUM(CASE WHEN stale = 1 THEN 1 ELSE 0 END) AS stale_count
        FROM documents GROUP BY collection ORDER BY collection
        """
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def semantic_search(
    query: str,
    *,
    top_k: int = 8,
    collection: str | None = None,
    include_content: bool = False,
) -> list[dict[str, Any]]:
    settings = get_settings()
    conn = _connect()
    if collection:
        rows = conn.execute(
            "SELECT path, chunk_index, content, embedding, collection FROM chunks WHERE collection = ?",
            (collection,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT path, chunk_index, content, embedding, collection FROM chunks"
        ).fetchall()
    conn.close()
    if not rows:
        return []

    query_vec = _embed_texts([query])[0]
    scored: list[tuple[float, str, int, str, str | None]] = []
    for row in rows:
        blob = row["embedding"]
        if blob is None:
            continue
        score = _cosine(query_vec, _unpack_embedding(blob))
        scored.append((score, row["path"], int(row["chunk_index"]), row["content"], row["collection"]))

    scored.sort(key=lambda item: item[0], reverse=True)
    max_content = settings.kb_search_max_chars
    results: list[dict[str, Any]] = []
    for score, path, chunk_index, content, coll in scored[:top_k]:
        excerpt = content.replace("\n", " ")
        if len(excerpt) > 200:
            excerpt = excerpt[:197] + "..."
        item: dict[str, Any] = {
            "path": path,
            "chunk_index": chunk_index,
            "score": round(score, 4),
            "excerpt": excerpt,
            "collection": coll or "workspace",
        }
        if include_content:
            body = content
            if len(body) > max_content:
                body = body[: max_content - 3] + "..."
            item["content"] = body
        results.append(item)
    return results


def index_stats() -> dict[str, int]:
    conn = _connect()
    chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    docs = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    conn.close()
    return {"chunks": int(chunks), "documents": int(docs)}


def ensure_rag_index() -> dict[str, int] | None:
    """Incremental RAG sync on session start. Full index when empty."""
    settings = get_settings()
    if not settings.rag_enabled or not settings.rag_auto_index:
        return None
    try:
        stats = index_stats()
        if stats["documents"] == 0:
            result = index_workspace(full=False)
            return {
                "added": int(result.get("files", 0)),
                "updated": 0,
                "skipped": 0,
                "stale": 0,
            }
        return sync_index()
    except OSError:
        return None
