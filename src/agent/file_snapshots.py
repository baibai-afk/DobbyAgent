"""Pre-edit file snapshots so a bad write can be undone.

Before ``write_file`` / ``edit_file`` overwrite a file we copy its current
content into ``<workspace>/.agent/backups/<flattened-path>.bak`` (one backup
per file — the most recent pre-edit state). ``TaskMemory.file_snapshots``
keeps the in-session pointer so ``revert_file`` can restore it.

Snapshotting is best-effort: any failure is swallowed so it never blocks the
actual write.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from agent.config import get_settings

_SANITIZE = re.compile(r"[^A-Za-z0-9._-]+")


def backup_dir() -> Path:
    return get_settings().resolve_workspace() / ".agent" / "backups"


def normalize_relpath(relpath: str) -> str:
    return relpath.replace("\\", "/").strip().lstrip("./")


def _safe_name(relpath: str) -> str:
    flat = normalize_relpath(relpath)
    return _SANITIZE.sub("__", flat) or "file"


def snapshot_before_write(memory: Any, relpath: str, target: Path) -> None:
    """Capture the current file state before an edit overwrites it."""
    if memory is None or not hasattr(memory, "record_file_snapshot"):
        return
    normalized = normalize_relpath(relpath)
    if not normalized:
        return
    try:
        if target.exists() and target.is_file():
            directory = backup_dir()
            directory.mkdir(parents=True, exist_ok=True)
            backup = directory / f"{_safe_name(normalized)}.bak"
            shutil.copy2(target, backup)
            memory.record_file_snapshot(normalized, backup_path=str(backup), existed=True)
        else:
            memory.record_file_snapshot(normalized, backup_path=None, existed=False)
    except OSError:
        # Never let a snapshot problem block the write itself.
        return


def restore_snapshot(memory: Any, relpath: str, target: Path) -> tuple[bool, str]:
    """Restore the most recent snapshot for ``relpath``. Returns (ok, message)."""
    if memory is None or not hasattr(memory, "latest_file_snapshot"):
        return False, "Snapshot history is unavailable in this session."
    normalized = normalize_relpath(relpath)
    snapshot = memory.latest_file_snapshot(normalized)
    if not snapshot:
        return False, f"No snapshot recorded for {relpath}; nothing to revert."

    if not snapshot.get("existed"):
        if target.exists() and target.is_file():
            try:
                target.unlink()
            except OSError as exc:
                return False, f"Failed to remove {relpath}: {exc}"
            memory.drop_file_snapshot(normalized)
            return True, f"Removed {relpath} (it did not exist before the last edit)."
        memory.drop_file_snapshot(normalized)
        return True, f"{relpath} is already absent; nothing to revert."

    backup_raw = snapshot.get("backup")
    backup = Path(str(backup_raw)) if backup_raw else None
    if backup is None or not backup.exists():
        return False, f"Snapshot for {relpath} is missing on disk."
    try:
        content = backup.read_text(encoding="utf-8", errors="replace")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    except OSError as exc:
        return False, f"Failed to restore {relpath}: {exc}"
    memory.drop_file_snapshot(normalized)
    return True, f"Reverted {relpath} to its previous version ({len(content)} bytes)."
