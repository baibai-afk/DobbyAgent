from __future__ import annotations

from agent.plugins.registry import (
    disable_plugin,
    enable_plugin,
    install_plugin,
    list_plugins,
    search_catalog,
)


def load_plugin_rows() -> list[dict[str, object]]:
    return list_plugins()


def format_plugin_row(plugin: dict[str, object]) -> str:
    name = str(plugin.get("name", ""))
    enabled = "on" if plugin.get("enabled") else "off"
    desc = str(plugin.get("description", ""))
    return f"[{enabled}] {name}: {desc}"


def toggle_plugin(name: str, *, enabled: bool) -> str | None:
    try:
        if enabled:
            enable_plugin(name)
        else:
            disable_plugin(name)
    except ValueError as exc:
        return str(exc)
    from agent.plugins.registry import apply_enabled_plugins
    from agent.registry_factory import invalidate_registry_cache

    apply_enabled_plugins()
    invalidate_registry_cache()
    return None


def install_plugin_source(source: str) -> tuple[str | None, str | None]:
    source = source.strip()
    if not source:
        return None, "Enter install source (name, URL, path, or zip)."
    target = source
    catalog_sha: str | None = None
    if not source.startswith(("http://", "https://", "/", ".")) and "\\" not in source and not source.endswith(".zip"):
        for item in search_catalog():
            if item.get("name") == source and item.get("url"):
                target = str(item["url"])
                catalog_sha = item.get("sha256")
                break
    try:
        name = install_plugin(target, expected_sha256=catalog_sha)
    except ValueError as exc:
        return None, str(exc)
    from agent.plugins.registry import apply_enabled_plugins
    from agent.registry_factory import invalidate_registry_cache

    apply_enabled_plugins()
    invalidate_registry_cache()
    return name, None
