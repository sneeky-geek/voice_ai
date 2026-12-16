"""All of Tommy's skills."""

from __future__ import annotations

from tommy.skills import media, notes, system, web
from tommy.skills.base import SkillRegistry


def default_registry() -> SkillRegistry:
    return SkillRegistry([*system.SKILLS, *notes.SKILLS, *media.SKILLS, *web.SKILLS])
