from __future__ import annotations

import json
import math
import re
import sqlite3
import struct
import time
from pathlib import Path
from typing import Any

from agent.config import get_settings


def session_ops_path() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "memory" / "session_ops.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(session_ops_path(), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS session_ops (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            step INTEGER NOT NULL,
            tool_name TEXT NOT NULL,
            arguments_json TEXT,
            result_excerpt TEXT NOT NULL,
            success INTEGER NOT NULL,
            created_at REAL NOT NULL,
            embedding BLOB
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_session_ops_session ON session_ops(session_id)"
    )
    return conn


def _embed_text(text: str) -> list[float]:
    vec = [0.0] * 64
    for token in re.findall(r"\w+", text.lower()):
        vec[hash(token) % 64] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _pack(vec: list[float]) -> bytes:
    return struct.pack(f"{len(vec)}f", *vec)


def _unpack(blob: bytes) -> list[float]:
    count = len(blob) // 4
    return list(struct.unpack(f"{count}f", blob))


def _cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(x * x for x in b)) or 1.0
    return dot / (na * nb)


def record_session_op(
    *,
    session_id: str,
    step: int,
    tool_name: str,
    arguments: dict[str, Any] | None,
    result_excerpt: str,
    success: bool,
) -> None:
    if not session_id:
        return
    excerpt = result_excerpt.strip()
    if len(excerpt) > 500:
        excerpt = excerpt[:497] + "..."
    text = f"{tool_name}: {excerpt}"
    vec = _embed_text(text)
    conn = _connect()
    conn.execute(
        """
        INSERT INTO session_ops (
            session_id, step, tool_name, arguments_json, result_excerpt, success, created_at, embedding
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session_id,
            step,
            tool_name,
            json.dumps(arguments or {}, ensure_ascii=False),
            excerpt,
            1 if success else 0,
            time.time(),
            _pack(vec),
        ),
    )
    conn.commit()
    conn.close()


def search_session_ops(
    query: str,
    *,
    session_id: str,
    top_k: int = 6,
) -> list[dict[str, Any]]:
    if not session_id:
        return []
    conn = _connect()
    rows = conn.execute(
        "SELECT * FROM session_ops WHERE session_id = ? ORDER BY created_at DESC LIMIT 500",
        (session_id,),
    ).fetchall()
    conn.close()
    if not rows:
        return []
    query_vec = _embed_text(query)
    scored: list[tuple[float, dict[str, Any]]] = []
    for row in rows:
        blob = row["embedding"]
        if not blob:
            continue
        score = _cosine(query_vec, _unpack(blob))
        scored.append((score, dict(row)))
    scored.sort(key=lambda x: x[0], reverse=True)
    results: list[dict[str, Any]] = []
    for score, row in scored[:top_k]:
        results.append(
            {
                "step": row["step"],
                "tool_name": row["tool_name"],
                "result_excerpt": row["result_excerpt"],
                "success": bool(row["success"]),
                "score": round(score, 4),
            }
        )
    return results
