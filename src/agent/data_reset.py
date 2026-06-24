from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from agent.config import get_settings

_PRESERVE_FILES = frozenset({
    "settings.json",
    "mcp.json.example",
})

_PRESERVE_DIRS = frozenset({
    "templates",
})


def agent_dir() -> Path:
    return get_settings().resolve_workspace() / ".agent"


def reset_agent_data(*, yes: bool = False) -> dict[str, int]:
    if not yes:
        raise ValueError("Pass yes=True to confirm agent data reset.")

    root = agent_dir()
    if not root.exists():
        return {"removed_files": 0, "removed_dirs": 0}

    removed_files = 0
    removed_dirs = 0

    for path in sorted(root.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        rel = path.relative_to(root)
        if not rel.parts:
            continue
        if rel.parts[0] in _PRESERVE_DIRS:
            continue
        if path.is_file() and path.name in _PRESERVE_FILES:
            continue
        if path.is_dir():
            if path == root:
                continue
            try:
                path.rmdir()
                removed_dirs += 1
            except OSError:
                pass
        elif path.is_file():
            try:
                path.unlink(missing_ok=True)
                removed_files += 1
            except OSError:
                pass

    _reset_sessions_db(root)
    _reset_schedules(root)
    _reset_lessons(root)

    for sub in ("runs", "goals", "reports", "logs", "skills", "rag"):
        sub_path = root / sub
        if sub_path.exists():
            shutil.rmtree(sub_path, ignore_errors=True)
            removed_dirs += 1
        sub_path.mkdir(parents=True, exist_ok=True)

    (root / "schedules").mkdir(parents=True, exist_ok=True)
    return {"removed_files": removed_files, "removed_dirs": removed_dirs}


def _reset_sessions_db(root: Path) -> None:
    db_path = root / "sessions.db"
    if not db_path.exists():
        return
    try:
        conn = sqlite3.connect(db_path)
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        for table in tables:
            conn.execute(f"DELETE FROM {table}")
        conn.commit()
        conn.close()
    except sqlite3.Error:
        db_path.unlink(missing_ok=True)


def _reset_schedules(root: Path) -> None:
    sched = root / "schedules"
    sched.mkdir(parents=True, exist_ok=True)
    jobs = sched / "jobs.json"
    jobs.write_text('{\n  "jobs": []\n}\n', encoding="utf-8")
    runs = sched / "runs.jsonl"
    runs.write_text("", encoding="utf-8")


def _reset_lessons(root: Path) -> None:
    path = root / "LESSONS.md"
    path.write_text("# Lessons\n\n", encoding="utf-8")
