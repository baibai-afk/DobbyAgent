from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from agent.desktop.schemas import SkillInitRequest
from agent.skills.init import init_skill
from agent.tui.skills_ui import load_skill_rows

router = APIRouter(prefix="/api/skills", tags=["skills"])


@router.get("")
def api_list_skills() -> list[dict[str, str]]:
    try:
        return load_skill_rows()
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/init")
def api_init_skill(body: SkillInitRequest) -> dict[str, Any]:
    try:
        path, error = init_skill(body.name, body.description)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    if error:
        raise HTTPException(status_code=400, detail=error)
    if not path:
        raise HTTPException(status_code=400, detail="Failed to create skill")
    return {"path": path, "name": body.name.strip()}
