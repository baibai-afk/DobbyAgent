from __future__ import annotations

import hashlib
import math
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from agent.config import get_settings


def meta_path() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "memory" / "meta.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(meta_path(), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS memory_records (
            id TEXT PRIMARY KEY,
            tier TEXT NOT NULL,
            source TEXT NOT NULL,
            content_hash TEXT,
            embedding_ref TEXT UNIQUE,
            content TEXT,
            session_id TEXT,
            run_id TEXT,
            created_at REAL NOT NULL,
            last_accessed REAL NOT NULL,
            access_count INTEGER NOT NULL DEFAULT 0,
            base_weight REAL NOT NULL DEFAULT 1.0,
            pinned INTEGER NOT NULL DEFAULT 0,
            cluster_id TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS memory_links (
            src_id TEXT NOT NULL,
            dst_id TEXT NOT NULL,
            link_type TEXT NOT NULL,
            score REAL NOT NULL DEFAULT 0,
            created_at REAL NOT NULL,
            PRIMARY KEY (src_id, dst_id, link_type)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS memory_clusters (
            cluster_id TEXT PRIMARY KEY,
            centroid_ref TEXT,
            label TEXT,
            updated_at REAL NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_memory_records_ref ON memory_records(embedding_ref)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_memory_records_cluster ON memory_records(cluster_id)"
    )
    return conn


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def upsert_record(
    *,
    embedding_ref: str,
    tier: str,
    source: str,
    content: str,
    session_id: str | None = None,
    run_id: str | None = None,
    record_id: str | None = None,
) -> str:
    now = time.time()
    digest = content_hash(content)
    rid = record_id or uuid.uuid4().hex[:16]
    conn = _connect()
    existing = conn.execute(
        "SELECT id FROM memory_records WHERE embedding_ref = ?",
        (embedding_ref,),
    ).fetchone()
    if existing:
        rid = existing["id"]
        conn.execute(
            """
            UPDATE memory_records SET content = ?, content_hash = ?, last_accessed = ?
            WHERE id = ?
            """,
            (content, digest, now, rid),
        )
    else:
        conn.execute(
            """
            INSERT INTO memory_records (
                id, tier, source, content_hash, embedding_ref, content,
                session_id, run_id, created_at, last_accessed
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (rid, tier, source, digest, embedding_ref, content, session_id, run_id, now, now),
        )
    conn.commit()
    conn.close()
    return rid


def get_record_by_ref(embedding_ref: str) -> dict[str, Any] | None:
    conn = _connect()
    row = conn.execute(
        "SELECT * FROM memory_records WHERE embedding_ref = ?",
        (embedding_ref,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def record_access(embedding_ref: str) -> None:
    now = time.time()
    conn = _connect()
    conn.execute(
        """
        UPDATE memory_records SET access_count = access_count + 1, last_accessed = ?
        WHERE embedding_ref = ?
        """,
        (now, embedding_ref),
    )
    conn.commit()
    conn.close()


def pin_record(embedding_ref: str, *, pinned: bool = True) -> bool:
    conn = _connect()
    cur = conn.execute(
        "UPDATE memory_records SET pinned = ? WHERE embedding_ref = ?",
        (1 if pinned else 0, embedding_ref),
    )
    conn.commit()
    conn.close()
    return cur.rowcount > 0


def forget_record(embedding_ref: str) -> bool:
    conn = _connect()
    row = conn.execute(
        "SELECT id FROM memory_records WHERE embedding_ref = ?",
        (embedding_ref,),
    ).fetchone()
    if not row:
        conn.close()
        return False
    rid = row["id"]
    conn.execute("DELETE FROM memory_links WHERE src_id = ? OR dst_id = ?", (rid, rid))
    conn.execute("DELETE FROM memory_records WHERE id = ?", (rid,))
    conn.commit()
    conn.close()
    return True


def decay_factor(last_accessed: float, *, half_life_days: float, pinned: bool) -> float:
    if pinned:
        return 1.0
    if half_life_days <= 0:
        return 1.0
    age_days = max(0.0, (time.time() - last_accessed) / 86400.0)
    return math.pow(0.5, age_days / half_life_days)


def apply_decay_to_results(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    settings = get_settings()
    half_life = settings.memory_decay_half_life_days
    scored: list[dict[str, Any]] = []
    for item in results:
        ref = f"rag:{item.get('path')}:{item.get('chunk_index', 0)}"
        meta = get_record_by_ref(ref)
        base_score = float(item.get("score", 0))
        if meta is None:
            upsert_record(
                embedding_ref=ref,
                tier="longterm",
                source="rag",
                content=item.get("excerpt") or item.get("content") or "",
            )
            meta = get_record_by_ref(ref) or {}
        pinned = bool(meta.get("pinned"))
        decay = decay_factor(float(meta.get("last_accessed", time.time())), half_life_days=half_life, pinned=pinned)
        access_boost = math.log1p(float(meta.get("access_count", 0)))
        weight = float(meta.get("base_weight", 1.0))
        effective = base_score * weight * decay * (1.0 + 0.1 * access_boost)
        enriched = dict(item)
        enriched["score"] = round(effective, 4)
        enriched["embedding_ref"] = ref
        scored.append(enriched)
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored


def add_link(src_id: str, dst_id: str, *, link_type: str, score: float = 0.0) -> None:
    if src_id == dst_id:
        return
    conn = _connect()
    conn.execute(
        """
        INSERT INTO memory_links (src_id, dst_id, link_type, score, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(src_id, dst_id, link_type) DO UPDATE SET score = excluded.score
        """,
        (src_id, dst_id, link_type, score, time.time()),
    )
    conn.commit()
    conn.close()


def expand_linked(record_ids: list[str], *, max_expand: int) -> list[dict[str, Any]]:
    if not record_ids or max_expand <= 0:
        return []
    conn = _connect()
    expanded: list[dict[str, Any]] = []
    seen = set(record_ids)
    for rid in record_ids:
        rows = conn.execute(
            """
            SELECT r.* FROM memory_links l
            JOIN memory_records r ON r.id = l.dst_id
            WHERE l.src_id = ?
            UNION
            SELECT r.* FROM memory_links l
            JOIN memory_records r ON r.id = l.src_id
            WHERE l.dst_id = ?
            LIMIT ?
            """,
            (rid, rid, max_expand),
        ).fetchall()
        for row in rows:
            if row["id"] in seen:
                continue
            seen.add(row["id"])
            expanded.append(dict(row))
            if len(expanded) >= max_expand:
                break
        if len(expanded) >= max_expand:
            break
    conn.close()
    return expanded


def assign_cluster(record_id: str, cluster_id: str, *, label: str | None = None) -> None:
    now = time.time()
    conn = _connect()
    conn.execute(
        "UPDATE memory_records SET cluster_id = ? WHERE id = ?",
        (cluster_id, record_id),
    )
    conn.execute(
        """
        INSERT INTO memory_clusters (cluster_id, centroid_ref, label, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cluster_id) DO UPDATE SET updated_at = excluded.updated_at,
            label = COALESCE(excluded.label, memory_clusters.label)
        """,
        (cluster_id, record_id, label, now),
    )
    conn.commit()
    conn.close()


def list_unclustered_records(*, limit: int = 100) -> list[dict[str, Any]]:
    conn = _connect()
    rows = conn.execute(
        """
        SELECT * FROM memory_records
        WHERE cluster_id IS NULL AND tier = 'longterm'
        ORDER BY created_at DESC LIMIT ?
        """,
        (limit,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def list_records_in_cluster(cluster_id: str) -> list[dict[str, Any]]:
    conn = _connect()
    rows = conn.execute(
        "SELECT * FROM memory_records WHERE cluster_id = ?",
        (cluster_id,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def run_decay_maintenance(*, stale_days: int = 90) -> dict[str, int]:
    cutoff = time.time() - stale_days * 86400
    conn = _connect()
    cur = conn.execute(
        """
        UPDATE memory_records SET base_weight = base_weight * 0.5
        WHERE pinned = 0 AND access_count = 0 AND created_at < ? AND base_weight > 0.1
        """,
        (cutoff,),
    )
    conn.commit()
    count = cur.rowcount
    conn.close()
    return {"decayed": count}
