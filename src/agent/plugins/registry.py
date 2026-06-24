from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.request import urlopen

from agent.config import get_settings
_extra_skill_dirs: list[Path] = []


def plugins_root() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "plugins"
    path.mkdir(parents=True, exist_ok=True)
    return path


def enabled_path() -> Path:
    return plugins_root() / "enabled.json"


def catalog_cache_path() -> Path:
    return plugins_root() / "catalog.cache.json"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_zip_bytes(data: bytes) -> bool:
    return len(data) >= 4 and data[:2] == b"PK"


def _find_plugin_root(base: Path) -> Path:
    if (base / "manifest.json").is_file():
        return base
    children = [p for p in base.iterdir() if p.is_dir()]
    if len(children) == 1 and (children[0] / "manifest.json").is_file():
        return children[0]
    raise ValueError(f"No manifest.json found under {base}")


def _install_tree(source: Path) -> str:
    manifest = _read_manifest(source)
    if manifest is None:
        raise ValueError(f"No manifest.json in {source}")
    name = str(manifest.get("name", source.name))
    dest = plugins_root() / name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest)
    return name


def _install_from_zip_path(path: Path) -> str:
    return _install_from_zip_bytes(path.read_bytes())


def _install_from_zip_bytes(data: bytes) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        zip_path = tmp_path / "plugin.zip"
        zip_path.write_bytes(data)
        extract_dir = tmp_path / "extract"
        extract_dir.mkdir()
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(extract_dir)
        plugin_root = _find_plugin_root(extract_dir)
        return _install_tree(plugin_root)


def _download_url(url: str, *, expected_sha256: str | None = None) -> bytes:
    with urlopen(url, timeout=60) as response:
        data = response.read()
    if expected_sha256:
        digest = _sha256_bytes(data)
        if digest.lower() != expected_sha256.lower():
            raise ValueError(
                f"Checksum mismatch for {url}: expected {expected_sha256}, got {digest}"
            )
    return data


def _read_manifest(plugin_dir: Path) -> dict[str, Any] | None:
    manifest_path = plugin_dir / "manifest.json"
    if not manifest_path.is_file():
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def list_plugins() -> list[dict[str, Any]]:
    plugins: list[dict[str, Any]] = []
    enabled = set(load_enabled())
    for plugin_dir in sorted(plugins_root().iterdir()):
        if not plugin_dir.is_dir() or plugin_dir.name == "__pycache__":
            continue
        manifest = _read_manifest(plugin_dir)
        if manifest is None:
            continue
        name = str(manifest.get("name", plugin_dir.name))
        plugins.append(
            {
                "name": name,
                "version": manifest.get("version", ""),
                "description": manifest.get("description", ""),
                "provides": manifest.get("provides", []),
                "enabled": name in enabled,
                "path": str(plugin_dir),
            }
        )
    return plugins


def load_enabled() -> list[str]:
    path = enabled_path()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    if isinstance(data, list):
        return [str(x) for x in data]
    if isinstance(data, dict):
        return [str(x) for x in data.get("enabled", [])]
    return []


def save_enabled(names: list[str]) -> None:
    enabled_path().write_text(
        json.dumps({"enabled": names}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _resolve_plugin(name: str) -> Path | None:
    direct = plugins_root() / name
    if direct.is_dir() and _read_manifest(direct):
        return direct
    for plugin_dir in plugins_root().iterdir():
        if not plugin_dir.is_dir():
            continue
        manifest = _read_manifest(plugin_dir)
        if manifest and str(manifest.get("name", plugin_dir.name)) == name:
            return plugin_dir
    return None


def install_plugin(source: str | Path, *, expected_sha256: str | None = None) -> str:
    source_str = str(source)
    if source_str.startswith(("http://", "https://")):
        return _install_from_url(source_str, expected_sha256=expected_sha256)
    path = Path(source).resolve()
    if path.suffix.lower() == ".zip":
        if expected_sha256:
            data = path.read_bytes()
            if _sha256_bytes(data).lower() != expected_sha256.lower():
                raise ValueError(f"Checksum mismatch for {path}")
            return _install_from_zip_bytes(data)
        return _install_from_zip_path(path)
    if not path.is_dir():
        raise ValueError(f"Not a directory or zip archive: {path}")
    return _install_tree(path)


def _install_from_url(url: str, *, expected_sha256: str | None = None) -> str:
    data = _download_url(url, expected_sha256=expected_sha256)
    if _is_zip_bytes(data):
        return _install_from_zip_bytes(data)
    try:
        manifest = json.loads(data.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Remote plugin URL did not return JSON or zip: {url}") from exc
    if not isinstance(manifest, dict):
        raise ValueError("Remote plugin manifest must be a JSON object")
    plugin_name = str(manifest.get("name", Path(urlparse(url).path).stem or "plugin"))
    dest = plugins_root() / plugin_name
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return plugin_name


def _parse_catalog_payload(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        items = data.get("plugins", [])
        return [item for item in items if isinstance(item, dict)]
    return []


def fetch_catalog(*, force: bool = False) -> list[dict[str, Any]]:
    settings = get_settings()
    url = (settings.plugins_catalog_url or "").strip()
    if not url:
        return []

    cache_path = catalog_cache_path()
    ttl = max(int(settings.plugins_catalog_ttl_sec), 0)
    if not force and cache_path.is_file() and ttl > 0:
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if (
                isinstance(cached, dict)
                and cached.get("url") == url
                and time.time() - float(cached.get("fetched_at", 0)) < ttl
            ):
                plugins = cached.get("plugins", [])
                if isinstance(plugins, list):
                    return [item for item in plugins if isinstance(item, dict)]
        except (json.JSONDecodeError, TypeError, ValueError):
            pass

    with urlopen(url, timeout=30) as response:
        raw = response.read()
    digest = _sha256_bytes(raw)
    data = json.loads(raw.decode("utf-8"))
    plugins = _parse_catalog_payload(data)
    cache_path.write_text(
        json.dumps(
            {
                "fetched_at": time.time(),
                "url": url,
                "sha256": digest,
                "plugins": plugins,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return plugins


def search_catalog(*, force: bool = False) -> list[dict[str, Any]]:
    return fetch_catalog(force=force)


def enable_plugin(name: str) -> None:
    plugin_dir = _resolve_plugin(name)
    if plugin_dir is None:
        raise ValueError(f"Unknown plugin: {name}")
    enabled = load_enabled()
    manifest = _read_manifest(plugin_dir) or {}
    plugin_name = str(manifest.get("name", name))
    if plugin_name not in enabled:
        enabled.append(plugin_name)
    save_enabled(enabled)


def disable_plugin(name: str) -> None:
    enabled = [n for n in load_enabled() if n != name]
    save_enabled(enabled)


def extra_skill_dirs() -> list[Path]:
    return list(_extra_skill_dirs)


def apply_enabled_plugins() -> None:
    global _extra_skill_dirs
    settings = get_settings()
    _extra_skill_dirs = []
    if not settings.plugins_enabled:
        return

    for name in load_enabled():
        plugin_dir = _resolve_plugin(name)
        if plugin_dir is None:
            continue
        manifest = _read_manifest(plugin_dir) or {}

        skills_rel = manifest.get("skills_dir", "skills")
        skills_path = plugin_dir / str(skills_rel)
        if skills_path.is_dir():
            _extra_skill_dirs.append(skills_path)

        prompts_rel = manifest.get("prompts_dir", "prompts")
        prompts_path = plugin_dir / str(prompts_rel)
        if prompts_path.is_dir():
            from agent.prompts.profiles import install_prompt_profile

            for child in prompts_path.iterdir():
                if child.is_dir() and (child / "profile.json").is_file():
                    try:
                        install_prompt_profile(child)
                    except ValueError:
                        pass

        templates_rel = manifest.get("templates_dir", "templates")
        templates_path = plugin_dir / str(templates_rel)
        if templates_path.is_dir():
            from agent.templates.packs import install_template_pack

            for child in templates_path.iterdir():
                if child.is_dir() and (child / "manifest.json").is_file():
                    try:
                        install_template_pack(child)
                    except ValueError:
                        pass

        mcp_fragment = manifest.get("mcp_fragment")
        if mcp_fragment:
            fragment_path = plugin_dir / str(mcp_fragment)
            if fragment_path.is_file():
                _merge_mcp_fragment(fragment_path)


def reset_plugin_state() -> None:
    global _extra_skill_dirs
    _extra_skill_dirs = []


def _merge_mcp_fragment(fragment_path: Path) -> None:
    from agent.mcp.config import load_mcp_config, save_mcp_config

    try:
        fragment = json.loads(fragment_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return
    if not isinstance(fragment, dict):
        return
    servers = fragment.get("servers", fragment)
    if not isinstance(servers, dict):
        return

    config = load_mcp_config()
    merged = dict(config.servers)
    for server_id, spec in servers.items():
        if server_id in merged:
            raise ValueError(
                f"Plugin MCP server '{server_id}' conflicts with existing mcp.json entry"
            )
        merged[server_id] = spec
    save_mcp_config({"servers": merged})
