from __future__ import annotations

from agent.skills.loader import Skill, default_skill_dirs, discover_skills

_registry: SkillRegistry | None = None


class SkillRegistry:
    def __init__(self, skills: list[Skill] | None = None) -> None:
        self._skills: dict[str, Skill] = {}
        if skills:
            for skill in skills:
                self._skills[skill.name] = skill

    def reload(self) -> None:
        self._skills = {s.name: s for s in discover_skills(default_skill_dirs())}

    def list(self) -> list[Skill]:
        return list(self._skills.values())

    def get(self, name: str) -> Skill | None:
        return self._skills.get(name)

    def search(self, query: str) -> list[Skill]:
        q = query.lower().strip()
        if not q:
            return self.list()
        results: list[Skill] = []
        for skill in self._skills.values():
            haystack = f"{skill.name} {skill.description} {skill.body}".lower()
            if q in haystack:
                results.append(skill)
        return results

    def match_score(self, text: str, skill: Skill) -> int:
        text_lower = text.lower()
        score = 0
        for token in text_lower.split():
            if len(token) < 3:
                continue
            if token in skill.description.lower():
                score += 2
            if token in skill.name.lower():
                score += 3
            if token in skill.body.lower():
                score += 1
        return score

    def best_match(self, goal: str) -> Skill | None:
        goal_lower = goal.lower()
        best: Skill | None = None
        best_score = 0
        for skill in self._skills.values():
            score = self.match_score(goal_lower, skill)
            if score > best_score:
                best_score = score
                best = skill
        return best if best_score > 0 else None


def get_skill_registry(*, reload: bool = False) -> SkillRegistry:
    global _registry
    if _registry is None or reload:
        try:
            skills = discover_skills(default_skill_dirs())
        except (OSError, ValueError):
            skills = []
        _registry = SkillRegistry(skills)
    return _registry


def reset_skill_registry() -> None:
    global _registry
    _registry = None
