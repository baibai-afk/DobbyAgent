"""Global pytest isolation for workspace-level side effects.

Several tests deliberately exercise the "switch workspace" flow through the
desktop API (``PATCH /api/config``).  By design that flow mirrors
``workspace_root`` into the *stable bootstrap* file ``<cwd>/.agent/settings.json``
(see ``agent.config.update_settings``), and it can also rewrite
``<cwd>/.agent/mcp.json`` (chrome-devtools sync) and ``<cwd>/.env``
(``agent.env_sync.sync_env_file``).

Without isolation those writes leak into the developer checkout: a temp
workspace path gets persisted into the real settings file and later tests then
share a half-configured process-wide ``Settings`` object (symptoms: tests
creating their sqlite schema in the wrong workspace, ``UNIQUE constraint failed:
session_meta.session_id``, etc.).

The autouse fixture below snapshots the process-wide settings object plus the
three real files before every test and restores them afterwards.  It is
test-only: production behaviour is intentionally left untouched.
"""

from __future__ import annotations

from pathlib import Path

import pytest


def _settings_path() -> Path:
    return Path.cwd() / ".agent" / "settings.json"


def _mcp_path() -> Path:
    return Path.cwd() / ".agent" / "mcp.json"


def _env_path() -> Path:
    return Path.cwd() / ".env"


class _Snapshot:
    """Byte-exact snapshot of a single file (or of its absence)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.existed = False
        self.data: bytes | None = None
        try:
            if path.is_file():
                self.data = path.read_bytes()
                self.existed = True
        except OSError:
            self.existed = False
            self.data = None

    def restore(self) -> None:
        try:
            if not self.existed:
                if self.path.exists() and self.path.is_file():
                    self.path.unlink()
                return
            current = self.path.read_bytes() if self.path.is_file() else None
            if current != self.data:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_bytes(self.data or b"")
        except OSError:
            # Never let cleanup mask the real test outcome.
            pass


@pytest.fixture(autouse=True)
def _isolate_workspace_side_effects(tmp_path, monkeypatch):
    """Restore cwd settings/env files and the cached settings object.

    Also redirects the session store (``.agent/sessions.db``) to a per-test
    temp file: desktop-API tests create sessions through the real chat
    endpoints, and without this every run leaves junk rows (e.g. the fixed
    ``sess-approve`` id) in the developer's real session database, which can
    then leak state back into later runs.
    """

    import agent.config as config_mod
    import agent.session_store as session_store

    snapshots = [_Snapshot(_settings_path()), _Snapshot(_mcp_path()), _Snapshot(_env_path())]
    saved_settings = config_mod._settings
    monkeypatch.setattr(
        session_store, "_db_path", lambda: tmp_path / "sessions.db", raising=True
    )

    try:
        yield
    finally:
        for snapshot in snapshots:
            snapshot.restore()
        # Force a rebuild from the restored bootstrap file so no test can
        # observe a stale workspace-bound Settings instance.
        config_mod._settings = saved_settings
