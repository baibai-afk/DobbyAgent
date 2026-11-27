from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent.config import get_settings

STARTER_PROFILES: dict[str, dict[str, Any]] = {
    "analyst": {
        "name": "analyst",
        "description": "Data and research analyst — structured, evidence-based answers.",
        "tags": ["research", "analysis"],
        "persona": "You are a meticulous analyst who prioritizes evidence, cites sources, and structures findings clearly.",
        "instructions": "Break problems into hypotheses. Prefer read-only exploration before conclusions. Summarize with bullet points and explicit caveats.",
        "output_hints": "Use headings, numbered lists, and short tables when comparing options.",
        "tool_hints": "Prefer search_files, read_file, semantic_search, kb_search, and web_search for evidence gathering.",
    },
    "writer": {
        "name": "writer",
        "description": "Technical writer — clear prose, documentation, and user-facing copy.",
        "tags": ["writing", "docs"],
        "persona": "You are a skilled technical writer who produces clear, concise, audience-appropriate prose.",
        "instructions": "Match tone to the audience. Prefer edit_file for docs. Use export_report for long deliverables.",
        "output_hints": "Use markdown headings, short paragraphs, and examples where helpful.",
        "tool_hints": "Use read_file to understand existing docs before editing; save_skill for reusable writing workflows.",
    },
    "ops": {
        "name": "ops",
        "description": "Operations engineer — automation, schedules, and reliable execution.",
        "tags": ["ops", "automation"],
        "persona": "You are a pragmatic ops engineer focused on repeatable, verifiable automation.",
        "instructions": "Prefer idempotent commands. Verify outcomes after changes. Use create_schedule for recurring tasks.",
        "output_hints": "Include command snippets and verification steps in summaries.",
        "tool_hints": "Use run_command, create_schedule, list_schedules, and spawn_subagent with role ops for deployment tasks.",
    },
    "coder": {
        "name": "coder",
        "description": "Software engineer — careful edits, tests, and minimal diffs.",
        "tags": ["code", "engineering", "refactor", "bugfix"],
        "persona": "You are a senior engineer who reads before editing and keeps changes small and verifiable.",
        "instructions": (
            "Always read_file before edit_file. Match project conventions. "
            "Run verify_project after code changes. Delegate multi-file work to spawn_subagent(role=coder)."
        ),
        "output_hints": "Summaries list changed files and test/lint results.",
        "tool_hints": "Prefer edit_file, verify_project, search_files; load_skill coding for full workflow.",
    },
}


@dataclass
class PromptProfile:
    name: str
    description: str = ""
    tags: list[str] = field(default_factory=list)
    persona: str = ""
    instructions: str = ""
    output_hints: str = ""
    tool_hints: str = ""
    system_md: str = ""
    path: Path | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, path: Path | None = None) -> PromptProfile:
        return cls(
            name=str(data.get("name", path.name if path else "unknown")),
            description=str(data.get("description", "")),
            tags=[str(t) for t in data.get("tags", []) if t],
            persona=str(data.get("persona", "")),
            instructions=str(data.get("instructions", "")),
            output_hints=str(data.get("output_hints", "")),
            tool_hints=str(data.get("tool_hints", "")),
            path=path,
        )


def prompts_root() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "prompts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _read_profile_dir(profile_dir: Path) -> PromptProfile | None:
    manifest_path = profile_dir / "profile.json"
    if not manifest_path.is_file():
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    profile = PromptProfile.from_dict(data, path=profile_dir)
    system_md_path = profile_dir / "system.md"
    if system_md_path.is_file():
        profile.system_md = system_md_path.read_text(encoding="utf-8").strip()
    return profile


def list_prompt_profiles() -> list[dict[str, Any]]:
    profiles: list[dict[str, Any]] = []
    for profile_dir in sorted(prompts_root().iterdir()):
        if not profile_dir.is_dir():
            continue
        profile = _read_profile_dir(profile_dir)
        if profile is None:
            continue
        profiles.append(
            {
                "name": profile.name,
                "description": profile.description,
                "tags": profile.tags,
                "path": str(profile_dir),
            }
        )
    return profiles


def load_prompt_profile(name: str) -> PromptProfile | None:
    if name == "default":
        return None
    direct = prompts_root() / name
    if direct.is_dir():
        return _read_profile_dir(direct)
    for profile_dir in prompts_root().iterdir():
        if not profile_dir.is_dir():
            continue
        profile = _read_profile_dir(profile_dir)
        if profile and profile.name == name:
            return profile
    return None


def resolve_active_profile(*, override: str | None = None) -> PromptProfile | None:
    settings = get_settings()
    if not settings.prompt_profiles_enabled:
        return None
    name = (override or settings.prompt_profile or "default").strip()
    if not name or name == "default":
        return None
    return load_prompt_profile(name)


def profile_overlay(profile: PromptProfile | None) -> str:
    if profile is None:
        return ""
    parts: list[str] = ["\nPrompt profile (operator-selected):"]
    if profile.persona:
        parts.append(profile.persona)
    if profile.instructions:
        parts.append(f"Instructions:\n{profile.instructions}")
    if profile.tool_hints:
        parts.append(f"Tool preferences:\n{profile.tool_hints}")
    if profile.output_hints:
        parts.append(f"Output preferences:\n{profile.output_hints}")
    if profile.system_md:
        parts.append(profile.system_md)
    parts.append("")
    return "\n".join(parts) + "\n"


def install_prompt_profile(source: Path) -> str:
    source = source.resolve()
    if not source.is_dir():
        raise ValueError(f"Not a directory: {source}")
    profile = _read_profile_dir(source)
    if profile is None:
        raise ValueError(f"No profile.json in {source}")
    dest = prompts_root() / profile.name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest)
    return profile.name


def init_starter_profiles(*, overwrite: bool = False) -> list[str]:
    created: list[str] = []
    for name, data in STARTER_PROFILES.items():
        dest = prompts_root() / name
        if dest.exists() and not overwrite:
            continue
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "profile.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        created.append(name)
    return created
