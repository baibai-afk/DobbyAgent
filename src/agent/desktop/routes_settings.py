from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from agent.branding import APP_NAME
from agent.config import all_available_models, get_settings, reset_settings, update_settings
from agent.custom_models import public_custom_models, test_model_connectivity
from agent.desktop import chat as chat_mod
from agent.desktop.schemas import SettingsPatchRequest, TestModelRequest
from agent.prompts.profiles import list_prompt_profiles

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def api_get_settings() -> dict[str, Any]:
    settings = get_settings()
    public = settings.to_public_dict()
    public["app_name"] = APP_NAME
    public["models"] = all_available_models()
    public["custom_models"] = public_custom_models()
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
    if body.shell_timeout is not None:
        updates["shell_timeout"] = body.shell_timeout
    if body.custom_models is not None:
        updates["custom_models"] = body.custom_models
    if body.add_custom_model:
        updates["add_custom_model"] = body.add_custom_model
    if body.add_custom_model_entry:
        updates["add_custom_model_entry"] = body.add_custom_model_entry
    if body.remove_custom_model:
        updates["remove_custom_model"] = body.remove_custom_model
    if body.skills_auto_create is not None:
        updates["skills_auto_create"] = body.skills_auto_create
    if body.skills_auto_create_confirm is not None:
        updates["skills_auto_create_confirm"] = body.skills_auto_create_confirm
    if body.subagent_max_parallel is not None:
        updates["subagent_max_parallel"] = body.subagent_max_parallel
    if body.vision_model is not None:
        updates["vision_model"] = body.vision_model.strip()
    if updates:
        try:
            update_settings(updates)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if body.workspace_root:
            reset_settings()
            chat_mod._runtimes.clear()
    return api_get_settings()


@router.post("/test-model")
def api_test_model(body: TestModelRequest) -> dict[str, Any]:
    if not body.model.strip():
        raise HTTPException(status_code=400, detail="model is required")
    return test_model_connectivity(
        body.model,
        api_base=body.api_base,
        api_key=body.api_key,
    )
