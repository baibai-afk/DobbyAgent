from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from agent.branding import APP_NAME
from agent.config import all_available_models, get_settings, reset_settings, update_settings
from agent.custom_models import probe_model_connectivity, public_custom_models
from agent.desktop import chat as chat_mod
from agent.desktop.schemas import EnvConfigPatchRequest, SettingsPatchRequest, TestModelRequest
from agent.mcp.manager import reset_mcp_manager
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


def _sync_runtime_max_steps() -> None:
    settings = get_settings()
    effective = settings.loop_max_steps()
    for runtime in chat_mod._runtimes.values():
        runtime.agent.max_steps = effective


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
    if body.browser_enabled is not None:
        updates["browser_enabled"] = body.browser_enabled
    if body.browser_headless is not None:
        updates["browser_headless"] = body.browser_headless
    if body.browser_trusted_hosts is not None:
        updates["browser_trusted_hosts"] = body.browser_trusted_hosts
    if body.browser_block_media is not None:
        updates["browser_block_media"] = body.browser_block_media
    if body.web_search_enabled is not None:
        updates["web_search_enabled"] = body.web_search_enabled
    if body.chrome_devtools_enabled is not None:
        updates["chrome_devtools_enabled"] = body.chrome_devtools_enabled
    if body.chrome_devtools_browser_url is not None:
        updates["chrome_devtools_browser_url"] = body.chrome_devtools_browser_url
    if body.max_steps is not None:
        updates["max_steps"] = body.max_steps
    if body.step_limit_enabled is not None:
        updates["step_limit_enabled"] = body.step_limit_enabled
    if body.require_tool_approval is not None:
        updates["require_tool_approval"] = body.require_tool_approval
    if body.approval_auto_allow_file_edits is not None:
        updates["approval_auto_allow_file_edits"] = body.approval_auto_allow_file_edits
    if body.session_trust_approvals is not None:
        updates["session_trust_approvals"] = body.session_trust_approvals
    if body.http_require_approval is not None:
        updates["http_require_approval"] = body.http_require_approval
    if body.command_whitelist is not None:
        updates["command_whitelist"] = body.command_whitelist
    if updates:
        try:
            update_settings(updates)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if body.max_steps is not None or body.step_limit_enabled is not None:
            _sync_runtime_max_steps()
        if body.workspace_root:
            reset_settings()
            chat_mod._runtimes.clear()
        elif body.chrome_devtools_enabled is not None or body.chrome_devtools_browser_url is not None:
            reset_mcp_manager()
    return api_get_settings()


@router.get("/env-config")
def api_get_env_config() -> dict[str, Any]:
    from agent.env_settings import get_env_config_payload

    return get_env_config_payload()


@router.patch("/env-config")
def api_patch_env_config(body: EnvConfigPatchRequest) -> dict[str, Any]:
    from agent.env_settings import patch_env_config

    if not body.values:
        raise HTTPException(status_code=400, detail="values is required")
    try:
        return patch_env_config(body.values)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (TypeError, OSError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/test-model")
def api_test_model(body: TestModelRequest) -> dict[str, Any]:
    if not body.model.strip():
        raise HTTPException(status_code=400, detail="model is required")
    return probe_model_connectivity(
        body.model,
        api_base=body.api_base,
        api_key=body.api_key,
        locale=body.locale or "en",
    )
