from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from agent.config import get_settings


def proposals_path() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "memory" / "proposals.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(proposals_path(), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS proposals (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            rationale TEXT NOT NULL,
            steps_json TEXT NOT NULL,
            source_run_ids TEXT NOT NULL DEFAULT '[]',
            confidence REAL NOT NULL DEFAULT 0.5,
            status TEXT NOT NULL DEFAULT 'draft',
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )
        """
    )
    return conn


def create_proposal(
    *,
    title: str,
    rationale: str,
    steps: list[str],
    source_run_ids: list[str] | None = None,
    confidence: float = 0.5,
) -> str:
    now = time.time()
    pid = uuid.uuid4().hex[:12]
    conn = _connect()
    conn.execute(
        """
        INSERT INTO proposals (
            id, title, rationale, steps_json, source_run_ids, confidence, status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, ?)
        """,
        (
            pid,
            title.strip(),
            rationale.strip(),
            json.dumps(steps, ensure_ascii=False),
            json.dumps(source_run_ids or [], ensure_ascii=False),
            confidence,
            now,
            now,
        ),
    )
    conn.commit()
    conn.close()
    return pid


def list_proposals(*, status: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    conn = _connect()
    if status:
        rows = conn.execute(
            "SELECT * FROM proposals WHERE status = ? ORDER BY created_at DESC LIMIT ?",
            (status, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM proposals ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    conn.close()
    return [_row_to_dict(row) for row in rows]


def get_proposal(proposal_id: str) -> dict[str, Any] | None:
    conn = _connect()
    row = conn.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
    conn.close()
    return _row_to_dict(row) if row else None


def update_proposal_status(proposal_id: str, status: str) -> bool:
    now = time.time()
    conn = _connect()
    cur = conn.execute(
        "UPDATE proposals SET status = ?, updated_at = ? WHERE id = ?",
        (status, now, proposal_id),
    )
    conn.commit()
    conn.close()
    return cur.rowcount > 0


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    try:
        data["steps"] = json.loads(data.pop("steps_json", "[]"))
    except json.JSONDecodeError:
        data["steps"] = []
    try:
        data["source_run_ids"] = json.loads(data.pop("source_run_ids", "[]"))
    except json.JSONDecodeError:
        data["source_run_ids"] = []
    return data
