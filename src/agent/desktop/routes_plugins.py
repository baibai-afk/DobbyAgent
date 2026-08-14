from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from agent.desktop.schemas import PluginInstallRequest, PluginToggleRequest
from agent.cli.tui.plugins_ui import install_plugin_source, load_plugin_rows, toggle_plugin

router = APIRouter(prefix="/api/plugins", tags=["plugins"])


@router.get("")
def api_list_plugins() -> list[dict[str, object]]:
    return load_plugin_rows()


@router.post("/toggle")
def api_toggle_plugin(body: PluginToggleRequest) -> dict[str, bool]:
    error = toggle_plugin(body.name, enabled=body.enabled)
    if error:
        raise HTTPException(status_code=400, detail=error)
    return {"ok": True}


@router.post("/install")
def api_install_plugin(body: PluginInstallRequest) -> dict[str, str]:
    name, error = install_plugin_source(body.source)
    if error:
        raise HTTPException(status_code=400, detail=error)
    return {"name": name or body.source}
