from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import time
import zipfile
from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.cross_memory import memory_path
from agent.memory_system import meta as meta_store
from agent.memory_system.proposals import proposals_path
from agent.memory_system.session_ops import session_ops_path
from agent.memory_system.vector.factory import get_vector_store, reset_vector_store_cache
from agent.rag.index import index_path
from agent.reasoning.lessons import lessons_path
from agent.session_store import sessions_db_path


MANIFEST_VERSION = 1


def _agent_dir() -> Path:
    return get_settings().resolve_workspace() / ".agent"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def export_memory_pack(
    out_path: Path,
    *,
    include_runs: bool = False,
) -> dict[str, Any]:
    workspace = get_settings().resolve_workspace()
    out_path = out_path.expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    files_meta: list[dict[str, str]] = []
    settings = get_settings()
    memory_settings = {
        "memory_vector_backend": settings.memory_vector_backend,
        "memory_tiered_recall_enabled": settings.memory_tiered_recall_enabled,
        "memory_l1_top_k": settings.memory_l1_top_k,
        "memory_l2_top_k": settings.memory_l2_top_k,
        "memory_decay_half_life_days": settings.memory_decay_half_life_days,
        "memory_link_expand_k": settings.memory_link_expand_k,
        "cross_memory_enabled": settings.cross_memory_enabled,
        "rag_enabled": settings.rag_enabled,
        "lessons_enabled": settings.lessons_enabled,
    }

    candidates: list[tuple[str, Path]] = [
        ("sessions.db", sessions_db_path()),
        ("rag/index.sqlite", index_path()),
        ("memory/meta.sqlite", meta_store.meta_path()),
        ("memory/session_ops.sqlite", session_ops_path()),
        ("memory/proposals.sqlite", proposals_path()),
        ("MEMORY.md", memory_path()),
        ("LESSONS.md", lessons_path()),
    ]

    kb_root = _agent_dir() / "kb"
    if kb_root.is_dir():
        for path in kb_root.rglob("*"):
            if path.is_file():
                rel = path.relative_to(_agent_dir())
                candidates.append((str(rel).replace("\\", "/"), path))

    if include_runs:
        runs_root = _agent_dir() / "runs"
        if runs_root.is_dir():
            for path in runs_root.rglob("*"):
                if path.is_file():
                    rel = path.relative_to(_agent_dir())
                    candidates.append((str(rel).replace("\\", "/"), path))

    store = get_vector_store()
    vector_snapshot_dir = _agent_dir() / "memory" / "_export_vector"
    if vector_snapshot_dir.exists():
        shutil.rmtree(vector_snapshot_dir)
    vector_snapshot_dir.mkdir(parents=True, exist_ok=True)
    vector_files = store.export_snapshot(vector_snapshot_dir)
    for name in vector_files:
        candidates.append((f"vector/{name}", vector_snapshot_dir / name))

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arc_name, src in candidates:
            if not src.is_file():
                continue
            zf.write(src, arcname=arc_name)
            files_meta.append({"path": arc_name, "sha256": _sha256(src)})

        manifest = {
            "version": MANIFEST_VERSION,
            "exported_at": time.time(),
            "workspace": str(workspace),
            "memory_settings": memory_settings,
            "files": files_meta,
        }
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

    if vector_snapshot_dir.exists():
        shutil.rmtree(vector_snapshot_dir)

    return {"path": str(out_path), "files": len(files_meta)}


def verify_memory_pack(pack_path: Path) -> dict[str, Any]:
    pack_path = pack_path.expanduser().resolve()
    if not pack_path.is_file():
        raise FileNotFoundError(f"Pack not found: {pack_path}")

    errors: list[str] = []
    with zipfile.ZipFile(pack_path, "r") as zf:
        if "manifest.json" not in zf.namelist():
            raise ValueError("Missing manifest.json")
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        for entry in manifest.get("files", []):
            arc = entry["path"]
            expected = entry.get("sha256")
            if arc not in zf.namelist():
                errors.append(f"Missing file: {arc}")
                continue
            if expected:
                data = zf.read(arc)
                actual = hashlib.sha256(data).hexdigest()
                if actual != expected:
                    errors.append(f"Checksum mismatch: {arc}")

    return {
        "valid": not errors,
        "errors": errors,
        "manifest": manifest,
        "file_count": len(manifest.get("files", [])),
    }


def import_memory_pack(
    pack_path: Path,
    *,
    merge: bool = True,
    include_runs: bool = False,
) -> dict[str, Any]:
    pack_path = pack_path.expanduser().resolve()
    verify = verify_memory_pack(pack_path)
    if not verify["valid"]:
        raise ValueError("Pack verification failed: " + "; ".join(verify["errors"]))

    agent_dir = _agent_dir()
    agent_dir.mkdir(parents=True, exist_ok=True)
    imported = 0
    vector_import_dir = agent_dir / "memory" / "_import_vector"
    if vector_import_dir.exists():
        shutil.rmtree(vector_import_dir)
    vector_import_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(pack_path, "r") as zf:
        for name in zf.namelist():
            if name == "manifest.json":
                continue
            if name.startswith("runs/") and not include_runs:
                continue
            if name.startswith("vector/"):
                dest = vector_import_dir / Path(name).name
                dest.write_bytes(zf.read(name))
                imported += 1
                continue
            dest = agent_dir / name
            if not merge and dest.is_file():
                dest.unlink()
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(name))
            imported += 1

    store = get_vector_store()
    stats = store.import_snapshot(vector_import_dir, merge=merge)
    reset_vector_store_cache()

    if vector_import_dir.exists():
        shutil.rmtree(vector_import_dir)

    return {"imported_files": imported, "vector": stats, "merge": merge}
