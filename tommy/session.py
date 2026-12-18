"""What the language model is told about the moment, kept by code rather than by the model.

Two short lines, built from facts, so a small model doesn't have to dig them out of the
conversation (and can't lose them when old turns are dropped):

- **Now:** what is going on: the song playing, running timers, lists. Added to each new
  message, so "pause it", "cancel the timer" and "what's on my list" work even after the
  conversation was reset.
- **Earlier:** what Tommy did before the conversation the model can see, from the action
  log. Added when old turns are dropped or a new conversation starts ("keep the facts,
  drop the chat").

The fine-tuned model is trained on exactly these lines (training/make_data.py), so both
are built here and nowhere else.
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterable
from typing import TYPE_CHECKING

from tommy.notes import Action

if TYPE_CHECKING:
    from tommy.skills.base import SkillContext

EARLIER_WINDOW_S = 3 * 3600  # how far back "Earlier:" looks
EARLIER_MAX = 6  # actions in it
LIST_ITEMS_SHOWN = 6

# Tommy's spoken confirmations, turned into what it did.
_PAST = [
    (re.compile(r"^Playing (.+)$"), r"played \1"),
    (re.compile(r"^Opening (.+)$"), r"opened \1"),
    (re.compile(r"^Closed (.+)$"), r"closed \1"),
    (re.compile(r"^Searching (?:for )?(.+)$"), r"searched for \1"),
    (re.compile(r"^Here are YouTube results for (.+)$"), r"searched YouTube for \1"),
    (re.compile(r"^(.+ timer), starting now$"), r"started a \1"),
    (re.compile(r"^Added (.+)$"), r"added \1"),
    (re.compile(r"^Removed (.+)$"), r"removed \1"),
    (re.compile(r"^Ticked off (.+)$"), r"ticked off \1"),
    (re.compile(r"^Volume (\d+) percent$"), r"set the volume to \1 percent"),
]
_NOTED = {"Noted.", "Saved.", "Got it."}


def did(action: Action) -> str:
    """'Playing Blinding Lights by The Weeknd.' -> 'played Blinding Lights by The Weeknd'."""
    said = action.said.split(". ")[0].rstrip(".")
    if action.said in _NOTED or action.intent == "note.add":
        return f'noted "{action.heard.rstrip(".")}"'
    for pattern, past in _PAST:
        if pattern.match(said):
            return pattern.sub(past, said)
    return said[:1].lower() + said[1:]


def clock(at: float) -> str:
    return time.strftime("%I:%M %p", time.localtime(at)).lstrip("0")


def earlier_line(actions: Iterable[Action]) -> str:
    done = [f"{did(a)} ({clock(a.at)})" for a in actions][-EARLIER_MAX:]
    return f"Earlier: {'; '.join(done)}." if done else ""


def format_now(
    playing: str = "",
    timers: Iterable[tuple[str, str]] = (),
    lists: dict[str, list[str]] | None = None,
    taking_notes: bool = False,
) -> str:
    """'Now: Spotify playing X by Y; pasta timer, 9 minutes left; shopping list: oats.'

    ``timers``: (name such as "pasta timer", time left as said). Empty when nothing's on.
    """
    parts = [f"Spotify {playing}"] if playing else []
    parts += [f"{name}, {left} left" for name, left in timers]
    for name, items in (lists or {}).items():
        shown = ", ".join(items[:LIST_ITEMS_SHOWN])
        more = f" and {len(items) - LIST_ITEMS_SHOWN} more" if len(items) > LIST_ITEMS_SHOWN else ""
        parts.append(f"{name} list: {shown}{more}")
    if taking_notes:
        parts.append("taking notes")
    return f"Now: {'; '.join(parts)}." if parts else ""


def now_line(ctx: SkillContext) -> str:
    from tommy.timers import left

    now = time.time()
    timers = [(t.name, left(t.ends - now)) for t in sorted(ctx.timers.running.values(),
                                                           key=lambda t: t.ends)][:3]  # fmt: skip
    taking = ctx.taking_notes is not None and ctx.taking_notes.active
    return format_now(ctx.now_playing, timers, ctx.notes.lists(), taking)


def earlier(ctx: SkillContext, before: float) -> str:
    """What Tommy did in the last few hours, up to ``before`` (where the chat starts)."""
    return earlier_line(ctx.notes.actions(time.time() - EARLIER_WINDOW_S, before))


_ECHO = re.compile(r"^\W*(?:now|earlier)\s*:|^\s*\[", re.I)


class EchoGuard:
    """Small models sometimes copy the format of these lines into their reply ("…\n\nNow:
    a joke about a bicycle."). Text from a line that starts like one is never spoken.

    Streamed text passes straight through, except after a line break, where a few
    characters are held until it's clear what the new line is.
    """

    def __init__(self) -> None:
        self.kept = ""  # everything let through
        self._held = "\n"  # the reply's start counts as a new line
        self._started = False
        self.stopped = False

    def feed(self, text: str) -> str:
        if self.stopped:
            return ""
        self._held += text
        out = ""
        while self._held:
            cut = self._held.find("\n")
            if cut == -1:
                out, self._held = out + self._held, ""
                break
            out += self._held[:cut]
            rest = self._held[cut:]
            line = rest.lstrip("\n")
            if len(line) < 10 and not _ECHO.match(line):  # can't tell yet
                self._held = rest
                break
            if _ECHO.match(line):
                self.stopped, self._held = True, ""
                break
            out += rest[: len(rest) - len(line)]  # the line breaks themselves
            self._held = line
        if not self._started and out:
            out, self._started = out.removeprefix("\n"), True  # the made-up first break
        self.kept += out
        return out

    def finish(self) -> str:
        """What's left at the end of the reply."""
        rest = "" if self.stopped or _ECHO.match(self._held.lstrip("\n")) else self._held
        if not self._started:
            rest = rest.removeprefix("\n")
        self._held = ""
        self.kept += rest
        return rest


def stt_hints(ctx: SkillContext) -> str:
    """Words speech-to-text should expect right now: list items, timer names, recent songs."""
    words: list[str] = []
    for items in ctx.notes.lists().values():
        words += items[-10:]
    words += [t.label for t in ctx.timers.running.values() if t.label]
    for a in ctx.notes.actions(time.time() - 24 * 3600)[-30:]:
        if a.intent == "media.play" and a.said.startswith("Playing "):
            words.append(a.said.removeprefix("Playing ").rstrip("."))
    unique = list(dict.fromkeys(w for w in words if w))[-20:]
    return f"{', '.join(unique)}." if unique else ""
