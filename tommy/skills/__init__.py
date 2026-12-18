"""All of Tommy's skills."""

from __future__ import annotations

from tommy.skills import history, media, notes, system, timers, web
from tommy.skills.base import SkillRegistry


def default_registry() -> SkillRegistry:
    return SkillRegistry(
        [*system.SKILLS, *timers.SKILLS, *notes.SKILLS, *media.SKILLS, *web.SKILLS, *history.SKILLS]
    )
