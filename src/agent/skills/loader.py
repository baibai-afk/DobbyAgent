from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.DOTALL)


@dataclass
class Skill:
    name: str
    description: str
    body: str
    path: Path
    source: str = "project"

    def summary(self) -> str:
        return f"{self.name}: {self.description}"


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = _FRONTMATTER_RE.match(text.strip())
    if not match:
        return {}, text.strip()

    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta, match.group(2).strip()


def load_skill_file(path: Path, *, source: str = "project") -> Skill:
    text = path.read_text(encoding="utf-8")
    meta, body = _parse_frontmatter(text)
    if not body:
        raise ValueError(f"Skill file has empty body: {path}")

    name = meta.get("name") or path.parent.name
    description = meta.get("description") or name
    return Skill(name=name, description=description, body=body, path=path, source=source)


def discover_skills(dirs: list[Path]) -> list[Skill]:
    skills: list[Skill] = []
    seen: set[str] = set()

    for base in dirs:
        if not base.is_dir():
            continue
        source = "user" if ".agent" in str(base) and "skills" in str(base) and str(base).startswith(str(Path.home())) else (
            "project" if str(base).endswith(".agent/skills") or str(base).endswith(".agent\\skills") else "custom"
        )
        for skill_dir in sorted(base.iterdir()):
            if not skill_dir.is_dir():
                continue
            skill_file = skill_dir / "SKILL.md"
            if not skill_file.is_file():
                continue
            skill = load_skill_file(skill_file, source=source)
            if skill.name in seen:
                raise ValueError(f"Duplicate skill name: {skill.name}")
            seen.add(skill.name)
            skills.append(skill)

    return skills


def default_skill_dirs() -> list[Path]:
    from agent.config import get_settings

    settings = get_settings()
    workspace = settings.resolve_workspace()
    dirs = [
        workspace / ".agent" / "skills",
        workspace / "skills",
        Path.home() / ".agent" / "skills",
    ]
    try:
        from agent.plugins.registry import extra_skill_dirs

        dirs.extend(extra_skill_dirs())
    except ImportError:
        pass
    return dirs
