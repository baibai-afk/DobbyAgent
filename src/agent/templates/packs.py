from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from agent.config import get_settings
from agent.schedule.templates import TEMPLATE_PROMPTS as BUILTIN_PROMPTS


def templates_root() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "templates" / "packs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _read_manifest(pack_dir: Path) -> dict[str, Any] | None:
    manifest_path = pack_dir / "manifest.json"
    if not manifest_path.is_file():
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    data.setdefault("name", pack_dir.name)
    return data


def list_template_packs() -> list[dict[str, Any]]:
    packs: list[dict[str, Any]] = []
    for pack_dir in sorted(templates_root().iterdir()):
        if not pack_dir.is_dir():
            continue
        manifest = _read_manifest(pack_dir)
        if manifest is None:
            continue
        manifest["path"] = str(pack_dir)
        packs.append(manifest)

    for name in sorted(BUILTIN_PROMPTS):
        if any(p.get("name") == name for p in packs):
            continue
        packs.append(
            {
                "name": name,
                "description": f"Built-in schedule template: {name}",
                "tags": ["builtin", "schedule"],
                "builtin": True,
            }
        )
    return packs


def _resolve_pack(name: str) -> Path | None:
    direct = templates_root() / name
    if direct.is_dir():
        return direct
    for pack_dir in templates_root().iterdir():
        if not pack_dir.is_dir():
            continue
        manifest = _read_manifest(pack_dir)
        if manifest and manifest.get("name") == name:
            return pack_dir
    return None


def install_template_pack(source: Path) -> str:
    source = source.resolve()
    if not source.is_dir():
        raise ValueError(f"Not a directory: {source}")
    manifest = _read_manifest(source)
    name = manifest.get("name", source.name) if manifest else source.name
    dest = templates_root() / name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest)
    return name


def apply_template(name: str, *, mode: str) -> dict[str, Any]:
    pack_dir = _resolve_pack(name)
    result: dict[str, Any] = {"name": name, "mode": mode}

    if mode in {"goal", "both"}:
        if pack_dir is not None:
            goal_path = pack_dir / "goal.txt"
            if goal_path.is_file():
                result["goal"] = goal_path.read_text(encoding="utf-8").strip()
            else:
                raise ValueError(f"Pack {name} has no goal.txt")
        else:
            raise ValueError(f"Unknown template pack: {name}")

    if mode in {"schedule", "both"}:
        if pack_dir is not None:
            schedule_path = pack_dir / "schedule.json"
            if schedule_path.is_file():
                result["schedule"] = json.loads(schedule_path.read_text(encoding="utf-8"))
            else:
                raise ValueError(f"Pack {name} has no schedule.json")
        elif name in BUILTIN_PROMPTS:
            result["schedule"] = {"template": name, "prompt": BUILTIN_PROMPTS[name]}
        else:
            raise ValueError(f"Unknown template: {name}")

    return result


def resolve_schedule_prompt(template: str | None, user_prompt: str | None) -> str:
    if template and template in BUILTIN_PROMPTS:
        base = BUILTIN_PROMPTS[template]
        if user_prompt and user_prompt.strip():
            return f"{base}\n\nAdditional instructions:\n{user_prompt.strip()}"
        return base

    if template:
        pack_dir = _resolve_pack(template)
        if pack_dir is not None:
            schedule_path = pack_dir / "schedule.json"
            if schedule_path.is_file():
                data = json.loads(schedule_path.read_text(encoding="utf-8"))
                prompt = str(data.get("prompt", "")).strip()
                if prompt:
                    if user_prompt and user_prompt.strip():
                        return f"{prompt}\n\nAdditional instructions:\n{user_prompt.strip()}"
                    return prompt
            goal_path = pack_dir / "goal.txt"
            if goal_path.is_file():
                return goal_path.read_text(encoding="utf-8").strip()
        raise ValueError(f"Unknown template: {template}")

    if not user_prompt or not user_prompt.strip():
        raise ValueError("prompt is required when no template is specified")
    return user_prompt.strip()
