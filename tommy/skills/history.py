"""'What was that song you played earlier?': search what Tommy did, from the action log."""

from __future__ import annotations

import re
import time

from pydantic import Field

from tommy.intents import Intent
from tommy.notes import Action
from tommy.session import clock, did
from tommy.skills.base import Skill, SkillArgs, SkillContext, SkillResult

LOOKS_BACK_S = 7 * 24 * 3600
SHOWN = 3

# "song" means anything played, "video" anything on YouTube, and so on.
_KINDS = [
    (re.compile(r"\b(?:songs?|music|tracks?|artists?|played|playing|play|albums?|playlists?)\b"),
     ("media.play",)),
    (re.compile(r"\b(?:videos?|youtube)\b"), ("media.youtube_play", "media.youtube_search")),
    (re.compile(r"\b(?:search(?:ed)?|look(?:ed)? up)\b"), ("web.search", "media.youtube_search")),
    (re.compile(r"\btimers?\b"), ("timer.set", "timer.cancel")),
    (re.compile(r"\b(?:apps?|opened|open)\b"), ("system.open_app", "web.open_url")),
    (re.compile(r"\breminders?\b"), ("reminder.add",)),
    (re.compile(r"\b(?:notes?|noted|wrote)\b"), ("note.add", "note.start")),
    (re.compile(r"\blists?\b"), ("list.add",)),
]  # fmt: skip
_FILLER = {"the", "a", "an", "that", "this", "you", "i", "me", "my", "earlier", "before",
           "last", "today", "what", "which", "was", "did", "just", "now", "time",
           "thing"}  # fmt: skip


def _day(at: float) -> str:
    days = (time.localtime().tm_yday - time.localtime(at).tm_yday) % 366
    return (
        ""
        if days == 0
        else " yesterday"
        if days == 1
        else time.strftime(" on %A", time.localtime(at))
    )


def find(actions: list[Action], about: str | None) -> list[Action]:
    """Newest first: actions of the kind asked about, else ones mentioning its words."""
    newest = actions[::-1]
    if not about:
        return newest
    about = about.lower()
    for pattern, intents in _KINDS:
        if pattern.search(about):
            return [a for a in newest if a.intent in intents]
    words = [w for w in re.findall(r"[\w']+", about) if w not in _FILLER]
    return [a for a in newest if all(w in f"{a.said} {a.heard}".lower() for w in words)]


class HistoryArgs(SkillArgs):
    about: str | None = Field(
        default=None, description="What kind of thing, e.g. 'song', 'video', 'timer', 'search'"
    )


async def history(args: HistoryArgs, ctx: SkillContext) -> SkillResult:
    found = find(ctx.notes.actions(time.time() - LOOKS_BACK_S), args.about)
    if not found:
        return SkillResult("I don't remember doing that." if args.about
                           else "I haven't done anything yet.")  # fmt: skip
    told = [f"At {clock(a.at)}{_day(a.at)}, I {did(a)}." for a in found[:SHOWN]]
    return SkillResult(" ".join(told))


SKILLS = [
    Skill(Intent.HISTORY, "Say what Tommy did earlier, newest first, e.g. the song it played "
          "or what it searched for. Use for 'what was that song you played earlier?'.",
          HistoryArgs, history),
]  # fmt: skip
