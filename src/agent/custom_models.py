from __future__ import annotations

import time
from typing import Any

from agent.settings_store import load_stored_settings, mask_api_key


def normalize_custom_model_entry(entry: Any) -> dict[str, str] | None:
    if isinstance(entry, str):
        model = entry.strip()
        if not model:
            return None
        return {"model": model, "label": "", "api_base": "", "api_key": ""}
    if isinstance(entry, dict):
        model = str(entry.get("model") or "").strip()
        if not model:
            return None
        return {
            "model": model,
            "label": str(entry.get("label") or "").strip(),
            "api_base": str(entry.get("api_base") or "").strip(),
            "api_key": str(entry.get("api_key") or "").strip(),
        }
    return None


def _load_raw_custom_models(workspace) -> list[Any]:
    stored = load_stored_settings(workspace=workspace)
    return list(stored.get("custom_models") or [])


def get_custom_models(*, workspace=None) -> list[dict[str, str]]:
    from agent.config import get_settings

    ws = workspace or get_settings().resolve_workspace()
    seen: set[str] = set()
    result: list[dict[str, str]] = []
    for raw in _load_raw_custom_models(ws):
        entry = normalize_custom_model_entry(raw)
        if entry is None or entry["model"] in seen:
            continue
        seen.add(entry["model"])
        result.append(entry)
    return result


def lookup_custom_model(model: str, *, workspace=None) -> dict[str, str] | None:
    for entry in get_custom_models(workspace=workspace):
        if entry["model"] == model:
            return entry
    return None


def all_available_model_ids() -> list[str]:
    from agent.config import AVAILABLE_MODELS

    seen: set[str] = set()
    result: list[str] = []
    for name in [*AVAILABLE_MODELS, *(e["model"] for e in get_custom_models())]:
        if name in seen:
            continue
        seen.add(name)
        result.append(name)
    return result


def public_custom_models() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for entry in get_custom_models():
        key = entry.get("api_key") or ""
        items.append(
            {
                "model": entry["model"],
                "label": entry.get("label") or "",
                "api_base": entry.get("api_base") or "",
                "api_key_configured": bool(key),
                "api_key_masked": mask_api_key(key) if key else None,
            }
        )
    return items


def litellm_extras_for_model(
    model: str,
    *,
    api_base: str | None = None,
    api_key: str | None = None,
) -> dict[str, Any]:
    entry = lookup_custom_model(model)
    extras: dict[str, Any] = {}
    base = (api_base or "").strip() or (entry.get("api_base") if entry else "")
    key = (api_key or "").strip() or (entry.get("api_key") if entry else "")
    if base:
        extras["api_base"] = base
    if key:
        extras["api_key"] = key
    return extras


def probe_model_connectivity(
    model: str,
    *,
    api_base: str | None = None,
    api_key: str | None = None,
    locale: str = "en",
) -> dict[str, Any]:
    """Probe a model by issuing a tiny completion.

    Named ``probe_*`` (not ``test_*``) on purpose: pytest collects any module-level
    ``test_*`` callable, so a ``test_`` prefix here broke test collection whenever the
    test suite imported this module.
    """
    from litellm import completion

    from agent.config import get_settings
    from agent.llm import _friendly_llm_error, request_timeout

    model_id = model.strip()
    if not model_id:
        return {"ok": False, "model": model_id, "error": "model is required"}

    settings = get_settings()
    probe_limit = max(30, min(settings.llm_timeout, 45))
    kwargs: dict[str, Any] = {
        "model": model_id,
        "messages": [{"role": "user", "content": "Reply with exactly: OK"}],
        "max_tokens": 16,
        "timeout": request_timeout(probe_limit),
        "num_retries": 0,
    }
    kwargs.update(litellm_extras_for_model(model_id, api_base=api_base, api_key=api_key))
    if "deepseek" in model_id.lower():
        kwargs["drop_params"] = True

    started = time.monotonic()
    try:
        response = completion(**kwargs)
        elapsed_ms = int((time.monotonic() - started) * 1000)
        content = (response.choices[0].message.content or "").strip()
        return {
            "ok": True,
            "model": model_id,
            "reply": content[:200],
            "elapsed_ms": elapsed_ms,
        }
    except Exception as exc:  # noqa: BLE001 - surfaced to caller
        elapsed_ms = int((time.monotonic() - started) * 1000)
        return {
            "ok": False,
            "model": model_id,
            "error": _friendly_llm_error(exc, model_id, locale),
            "elapsed_ms": elapsed_ms,
        }


def merge_custom_models_patch(
    existing: list[dict[str, str]],
    incoming: list[Any],
) -> list[dict[str, str]]:
    by_model = {entry["model"]: dict(entry) for entry in existing}
    seen: set[str] = set()
    merged: list[dict[str, str]] = []
    for raw in incoming:
        entry = normalize_custom_model_entry(raw)
        if entry is None or entry["model"] in seen:
            continue
        prev = by_model.get(entry["model"])
        if prev and not entry.get("api_key") and prev.get("api_key"):
            entry["api_key"] = prev["api_key"]
        seen.add(entry["model"])
        merged.append(entry)
    return merged


def add_custom_model_entry(existing: list[dict[str, str]], raw: Any) -> list[dict[str, str]]:
    entry = normalize_custom_model_entry(raw)
    if entry is None:
        return existing
    by_model = {item["model"]: dict(item) for item in existing}
    prev = by_model.get(entry["model"])
    if prev and not entry.get("api_key") and prev.get("api_key"):
        entry["api_key"] = prev["api_key"]
    by_model[entry["model"]] = entry
    return list(by_model.values())


def remove_custom_model_id(existing: list[dict[str, str]], model_id: str) -> list[dict[str, str]]:
    target = model_id.strip()
    return [entry for entry in existing if entry["model"] != target]
