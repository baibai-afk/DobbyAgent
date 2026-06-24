from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from agent.branding import APP_NAME
from agent.config import AVAILABLE_MODELS, get_settings, reset_settings, update_settings
from agent.desktop import chat as chat_mod
from agent.desktop.schemas import SettingsPatchRequest
from agent.prompts.profiles import list_prompt_profiles

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def api_get_settings() -> dict[str, Any]:
    settings = get_settings()
    public = settings.to_public_dict()
    public["app_name"] = APP_NAME
    public["models"] = AVAILABLE_MODELS
    public["prompt_profiles"] = [p.name for p in list_prompt_profiles()]
    return public


@router.patch("")
def api_patch_settings(body: SettingsPatchRequest) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    if body.openai_api_key:
        updates["openai_api_key"] = body.openai_api_key
    if body.anthropic_api_key:
        updates["anthropic_api_key"] = body.anthropic_api_key
    if body.deepseek_api_key:
        updates["deepseek_api_key"] = body.deepseek_api_key
    if body.default_model:
        updates["default_model"] = body.default_model
    if body.workspace_root:
        updates["workspace_root"] = body.workspace_root
    if updates:
        try:
            update_settings(updates)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if body.workspace_root:
            reset_settings()
            chat_mod._runtimes.clear()
    return api_get_settings()
