from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.tools.file import _resolve_safe_path

_DB_SUFFIXES = {".db", ".sqlite", ".sqlite3"}
_FORBIDDEN_KEYWORDS = re.compile(
    r"\b(attach|detach|pragma|vacuum|load_extension)\b",
    re.IGNORECASE,
)
_READ_PREFIX = re.compile(r"^\s*(with|select|explain)\b", re.IGNORECASE | re.DOTALL)


def resolve_db_path(path: str, *, must_exist: bool = True) -> Path:
    target = _resolve_safe_path(path)
    if target.suffix.lower() not in _DB_SUFFIXES:
        raise ValueError(f"Not a SQLite database path: {path}")
    if must_exist and not target.exists():
        raise FileNotFoundError(f"Database not found: {path}")
    return target


def _validate_single_statement(sql: str) -> str:
    stripped = sql.strip().rstrip(";")
    if ";" in stripped:
        raise ValueError("Only a single SQL statement is allowed")
    if _FORBIDDEN_KEYWORDS.search(stripped):
        raise ValueError("SQL statement contains forbidden keywords")
    return stripped


def _format_rows(columns: list[str], rows: list[tuple[Any, ...]], max_rows: int) -> str:
    if not columns:
        return "(no columns)"
    truncated = len(rows) > max_rows
    display_rows = rows[:max_rows]
    lines = [" | ".join(columns), " | ".join("---" for _ in columns)]
    for row in display_rows:
        lines.append(" | ".join(str(cell) if cell is not None else "" for cell in row))
    if truncated:
        lines.append(f"...({len(rows) - max_rows} more rows truncated)")
    return "\n".join(lines)


def run_sql(path: str, sql: str, *, readonly: bool) -> str:
    settings = get_settings()
    db_path = resolve_db_path(path, must_exist=readonly)
    statement = _validate_single_statement(sql)

    if not readonly and not db_path.exists():
        db_path.parent.mkdir(parents=True, exist_ok=True)

    if readonly:
        if not _READ_PREFIX.match(statement):
            raise ValueError("query_sqlite only allows SELECT, WITH, or EXPLAIN statements")
        uri = f"file:{db_path.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=settings.sqlite_query_timeout)
    else:
        if _READ_PREFIX.match(statement) and not statement.lower().strip().startswith("explain"):
            raise ValueError("Use query_sqlite for SELECT statements")
        conn = sqlite3.connect(str(db_path), timeout=settings.sqlite_query_timeout)

    try:
        conn.row_factory = sqlite3.Row
        cursor = conn.execute(statement)
        if cursor.description is None:
            conn.commit()
            return f"OK ({cursor.rowcount} rows affected)"
        rows = cursor.fetchall()
        columns = [col[0] for col in cursor.description]
        return _format_rows(columns, [tuple(row) for row in rows], settings.sqlite_max_rows)
    finally:
        conn.close()
