from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException

from agent.config import get_settings
from agent.cross_memory import memory_path, read_memory
from agent.cross_memory import update_memory
from agent.desktop.schemas import MemoryContentPatchRequest, MemoryExportRequest
from agent.memory_system.cluster import run_clustering_job
from agent.memory_system.export import export_memory_pack
from agent.memory_system.meta import run_decay_maintenance
from agent.memory_system.proposals import list_proposals
from agent.memory_system.vector.factory import get_vector_store

router = APIRouter(prefix="/api/memory", tags=["memory"])


@router.get("")
def api_memory_show() -> dict[str, Any]:
    settings = get_settings()
    store = get_vector_store()
    return {
        "path": str(memory_path()),
        "content": read_memory(),
        "vector_backend": settings.memory_vector_backend,
        "tiered_recall": settings.memory_tiered_recall_enabled,
        "cross_memory_enabled": settings.cross_memory_enabled,
        "memory_auto_recall": settings.memory_auto_recall,
        "stats": store.stats(),
    }


@router.patch("/content")
def api_memory_patch_content(body: MemoryContentPatchRequest) -> dict[str, Any]:
    update_memory(body.content, append=False)
    return api_memory_show()


@router.post("/index")
def api_memory_index() -> dict[str, str]:
    from agent.kb.store import index_memory_file

    try:
        rel = index_memory_file()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"indexed": rel}


@router.post("/export")
def api_memory_export(body: MemoryExportRequest) -> dict[str, Any]:
    workspace = get_settings().resolve_workspace()
    backup_dir = workspace / ".agent" / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    name = body.filename or f"memory-{date.today().isoformat()}.agentmem.zip"
    out = backup_dir / name
    return export_memory_pack(out)


@router.post("/cluster")
def api_memory_cluster(limit: int = 50) -> dict[str, int]:
    return run_clustering_job(limit=limit)


@router.post("/decay")
def api_memory_decay(stale_days: int = 90) -> dict[str, int]:
    return run_decay_maintenance(stale_days=stale_days)


@router.get("/proposals")
def api_memory_proposals(status: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    return list_proposals(status=status, limit=limit)


@router.post("/proposals/{proposal_id}/apply")
def api_memory_proposal_apply(proposal_id: str) -> dict[str, Any]:
    from agent.memory_system.proposals import get_proposal, update_proposal_status

    proposal = get_proposal(proposal_id.strip())
    if not proposal:
        raise HTTPException(status_code=404, detail=f"Proposal not found: {proposal_id}")
    update_proposal_status(proposal_id.strip(), "accepted")
    proposal["status"] = "accepted"
    return proposal


@router.post("/proposals/{proposal_id}/dismiss")
def api_memory_proposal_dismiss(proposal_id: str) -> dict[str, Any]:
    from agent.memory_system.proposals import get_proposal, update_proposal_status

    proposal = get_proposal(proposal_id.strip())
    if not proposal:
        raise HTTPException(status_code=404, detail=f"Proposal not found: {proposal_id}")
    update_proposal_status(proposal_id.strip(), "dismissed")
    proposal["status"] = "dismissed"
    return proposal
