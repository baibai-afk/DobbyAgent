from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from agent.config import get_settings
from agent.desktop.schemas import SkillInitRequest, SkillUpdateRequest
from agent.skills.init import init_skill
from agent.skills.loader import load_skill_file, _parse_frontmatter
from agent.skills.registry import get_skill_registry
from agent.skills.writer import SkillWriteError, validate_skill_name, write_skill
from agent.cli.tui.skills_ui import load_skill_rows

router = APIRouter(prefix="/api/skills", tags=["skills"])


def _workspace_skill_file(name: str) -> Path:
    validate_skill_name(name)
    settings = get_settings()
    return settings.resolve_workspace() / ".agent" / "skills" / name / "SKILL.md"


@router.get("")
def api_list_skills() -> list[dict[str, str]]:
    try:
        return load_skill_rows()
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/{name}")
def api_get_skill(name: str) -> dict[str, Any]:
    path = _workspace_skill_file(name)
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"Skill not found: {name}")
    try:
        skill = load_skill_file(path)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    text = path.read_text(encoding="utf-8")
    meta, _ = _parse_frontmatter(text)
    return {
        "name": skill.name,
        "description": skill.description,
        "body": skill.body,
        "keywords": meta.get("keywords", ""),
        "path": str(path),
    }


@router.put("/{name}")
def api_update_skill(name: str, body: SkillUpdateRequest) -> dict[str, Any]:
    path = _workspace_skill_file(name)
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"Skill not found: {name}")
    settings = get_settings()
    try:
        updated = write_skill(
            name,
            body.description,
            body.body,
            workspace=settings.resolve_workspace(),
            keywords=body.keywords or None,
            overwrite=True,
        )
    except SkillWriteError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"path": str(updated), "name": name}


@router.delete("/{name}")
def api_delete_skill(name: str) -> dict[str, str]:
    path = _workspace_skill_file(name)
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"Skill not found: {name}")
    skill_dir = path.parent
    try:
        shutil.rmtree(skill_dir)
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    get_skill_registry(reload=True)
    return {"status": "deleted", "name": name}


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
