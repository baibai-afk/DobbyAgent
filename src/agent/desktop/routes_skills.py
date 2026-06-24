from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from agent.desktop.schemas import SkillInitRequest
from agent.tui.skills_ui import init_skill, load_skill_rows

router = APIRouter(prefix="/api/skills", tags=["skills"])


@router.get("")
def api_list_skills() -> list[dict[str, str]]:
    return load_skill_rows()


@router.post("/init")
def api_init_skill(body: SkillInitRequest) -> dict[str, Any]:
    path, error = init_skill(body.name, body.description)
    if error:
        raise HTTPException(status_code=400, detail=error)
    return {"path": path, "name": body.name.strip()}
