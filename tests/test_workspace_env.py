"""The .env that Settings reads must be the one the workspace writes.

Regression for a real bug: ``env_settings.env_file_path`` writes
``<workspace>/.env``, while ``SettingsConfigDict(env_file=".env")`` resolves
against the *process cwd*.  After switching workspace, env edits were written
to one file and read from another, so the change silently never took effect
("I changed it and nothing happened").  The same mismatch made
``test_env_config_get_and_patch`` order-dependent: the value it observed
depended on which .env the test runner happened to cwd in.
"""

from __future__ import annotations

from pathlib import Path

from agent.config import (
    ensure_default_workspace,
    get_settings,
    reset_settings,
    update_settings,
)
from agent.env_settings import env_file_path


def _make_workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "ws"
    (workspace / ".agent").mkdir(parents=True)
    return workspace


def test_env_file_read_matches_write_path(tmp_path: Path) -> None:
    """Whatever env_file_path() writes is exactly what Settings reads back."""
    workspace = _make_workspace(tmp_path)

    update_settings({"workspace_root": str(workspace)})
    reset_settings()
    assert env_file_path() == workspace.resolve() / ".env"

    (workspace / ".env").write_text("BROWSER_ENABLED=false\n", encoding="utf-8")
    reset_settings()

    assert get_settings().browser_enabled is False


def test_ensure_default_workspace_never_overrides_choice(tmp_path: Path) -> None:
    """An explicit workspace is left alone, even if it is a source checkout."""
    workspace = _make_workspace(tmp_path)
    update_settings({"workspace_root": str(workspace)})

    assert ensure_default_workspace() == workspace.resolve()
