"""Sync dev changes into the installed Orion Agent — the ritual, scripted.

Replaces the hand-typed backup/tar/compileall/asar dance that has bitten us
more than once (the asar electron/ layer flattening being the worst offender).

Usage:
    python scripts/sync_installed.py                # backend + frontend
    python scripts/sync_installed.py --backend-only # skip npm build + asar
    python scripts/sync_installed.py --verify       # sync then re-verify imports
    python scripts/sync_installed.py --rollback <backup-dir>

Safety:
- refuses to run while ``Orion Agent.exe`` is running (Python modules are
  loaded at process start; hot-replacing files would be silently ignored);
- always backs up app.asar + the agent source tree first;
- after packing, re-extracts the asar and asserts ``electron/dist/main.js``
  survived with the right content — the exact failure mode that once produced
  an uninstallable build.
"""

from __future__ import annotations

import argparse
import compileall
import hashlib
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import NoReturn

PROJECT = Path(__file__).resolve().parent.parent
INSTALL_ROOT = Path(
    r"C:\Users\baijinhua150\AppData\Local\Programs\Orion Agent"
)
BACKUP_ROOT = PROJECT / "release" / ".installed-sync-backup"


def fail(message: str) -> NoReturn:
    print(f"[sync] ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def md5(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def assert_not_running() -> None:
    # tasklist emits localized text (GBK on zh-CN). text=True decodes as UTF-8
    # and raises inside the subprocess reader thread, silently swallowing the
    # result — which made this guard a no-op. Decode with errors replaced and
    # match the bare image name instead of localized prose.
    result = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq Orion Agent.exe", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if "orion agent.exe" in (result.stdout or "").lower():
        fail("Orion Agent is running — quit it first (Python modules load at process start).")


def backup(resources: Path) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = BACKUP_ROOT / stamp
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(resources / "app.asar", target / "app.asar")
    shutil.copytree(
        resources / "python-env" / "Lib" / "site-packages" / "agent",
        target / "agent-src",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    print(f"[sync] backup ok -> {target}")
    return target


def _resolve_exe(name: str) -> str:
    """Resolve npm/npx to their full path — Windows needs npm.cmd, not npm."""
    resolved = shutil.which(name)
    if not resolved:
        fail(f"{name} not found on PATH")
    return resolved


def sync_backend(site_packages_agent: Path) -> None:
    source = PROJECT / "src" / "agent"
    # Overlay dev files onto the install. A wholesale rmtree+copytree triggers
    # the environment's bulk-delete guard (hundreds of files) and, more
    # importantly, is unnecessary: we only need source files added/updated and
    # orphans removed. Backups are taken before this step either way.
    site_packages_agent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        source,
        site_packages_agent,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    # Report (do not delete) orphan modules. Deleting files here trips the
    # environment's bulk-delete guard; compileall(force=True) already overwrites
    # every stale .pyc, so removal is unnecessary for the common case.
    src_rel = {
        p.relative_to(source).as_posix()
        for p in source.rglob("*")
        if p.is_file() and p.suffix != ".pyc" and "__pycache__" not in p.parts
    }
    orphans = [
        p.relative_to(site_packages_agent).as_posix()
        for p in site_packages_agent.rglob("*")
        if p.is_file()
        and p.suffix == ".py"
        and "__pycache__" not in p.parts
        and p.relative_to(site_packages_agent).as_posix() not in src_rel
    ]
    if orphans:
        print(f"[sync] WARNING: {len(orphans)} orphan .py in install (remove manually if stale):")
        for rel in orphans[:20]:
            print(f"[sync]   {rel}")
    ok = compileall.compile_dir(str(site_packages_agent), quiet=2, force=True)
    if not ok:
        fail("compileall reported syntax errors — the installed copy is broken")
    print("[sync] backend synced + compiled")


def sync_frontend() -> None:
    subprocess.run([_resolve_exe("npm"), "run", "build"], cwd=PROJECT, check=True)
    print("[sync] frontend built")


def repack_asar(resources: Path) -> None:
    work = Path(time.strftime(f"{tempdir()}/orion-asar-%Y%m%d%H%M%S"))
    app_dir = work / "app"
    work.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [_resolve_exe("npx"), "asar", "extract", str(resources / "app.asar"), str(app_dir)],
        cwd=PROJECT,
        check=True,
    )
    (app_dir / "electron" / "dist").parent.mkdir(parents=True, exist_ok=True)
    if (app_dir / "electron" / "dist").exists():
        shutil.rmtree(app_dir / "electron" / "dist")
    shutil.copytree(PROJECT / "electron" / "dist", app_dir / "electron" / "dist")
    if (app_dir / "frontend" / "dist").exists():
        shutil.rmtree(app_dir / "frontend" / "dist")
    shutil.copytree(PROJECT / "frontend" / "dist", app_dir / "frontend" / "dist")
    packed = work / "packed.asar"
    subprocess.run([_resolve_exe("npx"), "asar", "pack", str(app_dir), str(packed)], cwd=PROJECT, check=True)

    # The flattening trap: verify the electron layer survived before replacing.
    verify_dir = work / "verify"
    subprocess.run(
        [_resolve_exe("npx"), "asar", "extract", str(packed), str(verify_dir)], cwd=PROJECT, check=True
    )
    main_js = verify_dir / "electron" / "dist" / "main.js"
    if not main_js.is_file():
        fail("asar verify failed: electron/dist/main.js missing — layer flattened?")
    if md5(main_js) != md5(PROJECT / "electron" / "dist" / "main.js"):
        fail("asar verify failed: main.js content differs after repack")

    shutil.copy2(packed, resources / "app.asar")
    shutil.rmtree(work, ignore_errors=True)
    print("[sync] app.asar repacked + verified")


def tempdir() -> str:
    import tempfile

    return tempfile.gettempdir()


def verify_imports(site_packages_agent: Path) -> None:
    code = (
        "import sys; sys.path.insert(0, r'%s'); "
        "import agent.loop, agent.desktop.serve, agent.provenance; print('imports OK')"
        % site_packages_agent
    )
    python = INSTALL_ROOT / "resources" / "python-env" / "Scripts" / "python.exe"
    if not python.is_file():  # older venv layouts put python.exe at the root
        python = INSTALL_ROOT / "resources" / "python-env" / "python.exe"
    executable = python if python.is_file() else sys.executable
    subprocess.run([str(executable), "-c", code], check=True)
    print("[sync] installed copy imports cleanly")


def rollback(backup_dir: Path) -> None:
    resources = INSTALL_ROOT / "resources"
    assert_not_running()
    if not (backup_dir / "app.asar").is_file():
        fail(f"backup dir {backup_dir} has no app.asar")
    agent_src = backup_dir / "agent-src"
    if not agent_src.is_dir():
        fail(f"backup dir {backup_dir} has no agent-src — refusing to wipe the install")
    target = resources / "python-env" / "Lib" / "site-packages" / "agent"
    shutil.copy2(backup_dir / "app.asar", resources / "app.asar")
    target.mkdir(parents=True, exist_ok=True)
    shutil.copytree(agent_src, target, dirs_exist_ok=True)
    # Restore means: files in the backup win. Files added after the backup are
    # reported but not deleted (bulk-delete guard); harmless for imports.
    src_rel = {p.relative_to(agent_src).as_posix() for p in agent_src.rglob("*") if p.is_file()}
    orphans = [
        p.relative_to(target).as_posix()
        for p in target.rglob("*")
        if p.is_file() and p.relative_to(target).as_posix() not in src_rel
    ]
    if orphans:
        print(f"[rollback] note: {len(orphans)} file(s) newer than backup left in place")
    compileall.compile_dir(str(target), quiet=2, force=True)
    print(f"[sync] rolled back to {backup_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend-only", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--rollback", metavar="BACKUP_DIR")
    args = parser.parse_args()

    if args.rollback:
        rollback(Path(args.rollback))
        return

    assert_not_running()
    resources = INSTALL_ROOT / "resources"
    site_packages_agent = resources / "python-env" / "Lib" / "site-packages" / "agent"
    if not site_packages_agent.is_dir():
        fail(f"installed agent tree not found: {site_packages_agent}")

    backup(resources)
    sync_backend(site_packages_agent)
    if not args.backend_only:
        sync_frontend()
        repack_asar(resources)
    if args.verify:
        verify_imports(site_packages_agent)
    print("[sync] done")


if __name__ == "__main__":
    main()
