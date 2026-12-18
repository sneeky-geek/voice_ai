"""Timer skills: start, change, cancel, and how long is left (the timers: tommy/timers.py)."""

from __future__ import annotations

import re
import time

from pydantic import Field

from tommy.intents import Intent
from tommy.skills.base import Skill, SkillArgs, SkillContext, SkillResult
from tommy.timers import Timer, describe_duration, left

CORRECTION_WINDOW_S = 60.0  # a new length this soon after a timer started replaces it

# "make it 15", "change the timer to…", "I meant eighteen", "actually ten", "not 5, 15"
_CHANGE = re.compile(
    r"\b(?:make (?:it|that|the)|change|meant|instead|actually|switch|not (?:that|\w+ \w+),)",
    re.I,
)
_ANOTHER = re.compile(r"\b(?:another|second|also|too|one more|separate|new timer|as well)\b", re.I)
_DURATION_WORDS = re.compile(r"\b(?:seconds?|minutes?|mins?|hours?)\b", re.I)


class TimerArgs(SkillArgs):
    seconds: int = Field(ge=1, le=24 * 3600, description="Timer length in seconds")
    label: str | None = Field(default=None, description="Optional name, e.g. 'pasta'")


async def timer_set(args: TimerArgs, ctx: SkillContext) -> SkillResult:
    # Models sometimes repeat the length as the name ("10 minutes ten minutes timer").
    label = None if args.label and _DURATION_WORDS.search(args.label) else args.label
    old = _being_changed(ctx, label)
    if old:  # "No, make it 15": change that timer instead of starting a second one
        ctx.timers.stop(ctx, old)
        label = label or old.label
    timer = ctx.timers.start(ctx, label or "", args.seconds, time.time() + args.seconds)
    if old:
        return SkillResult(f"Changed your {old.name} to {describe_duration(args.seconds)}.")
    return SkillResult(f"{timer.spoken.capitalize()}, starting now.")


def _being_changed(ctx: SkillContext, label: str | None) -> Timer | None:
    """The running timer this one replaces, if the user is correcting rather than adding.

    A correction says so ("make it", "I meant", "change the pasta timer"), or comes within
    a minute of the timer starting. "Another" or "also" always means a second timer.
    """
    if _ANOTHER.search(ctx.heard):
        return None
    named = ctx.timers.matching(label) if label else []
    old = named[-1] if named else ctx.timers.newest()
    if old is None:
        return None
    if label and not named:  # a new name: a second timer, unless they say it's a change
        return old if _CHANGE.search(ctx.heard) else None
    just_started = time.monotonic() - old.started < CORRECTION_WINDOW_S
    return old if just_started or _CHANGE.search(ctx.heard) else None


class TimerCancelArgs(SkillArgs):
    label: str | None = Field(
        default=None, description="Which timer, e.g. 'pasta'; empty for the latest"
    )
    all: bool = Field(default=False, description="Cancel every timer")


async def timer_cancel(args: TimerCancelArgs, ctx: SkillContext) -> SkillResult:
    timers = ctx.timers.matching(args.label)
    if not timers:
        if args.label and ctx.timers.running:
            return SkillResult(f"There's no {args.label} timer running.", ok=False)
        return SkillResult("There's no timer running.", ok=False)
    if not args.all and not args.label:
        newest = ctx.timers.newest()
        timers = [newest] if newest else timers
    for t in timers:
        ctx.timers.stop(ctx, t)
    if len(timers) == 1:
        return SkillResult(f"Cancelled your {timers[0].spoken}.")
    return SkillResult(f"Cancelled all {len(timers)} timers.")


class TimerShowArgs(SkillArgs):
    label: str | None = Field(default=None, description="Which timer, e.g. 'pasta'; empty for all")


async def timer_show(args: TimerShowArgs, ctx: SkillContext) -> SkillResult:
    timers = ctx.timers.matching(args.label)
    if not timers:
        return SkillResult("No timers running.")
    now = time.time()
    said = " ".join(f"{left(t.ends - now).capitalize()} left on your {t.name}." for t in timers[:3])
    more = f" And {len(timers) - 3} more." if len(timers) > 3 else ""
    return SkillResult(said + more)


SKILLS = [
    Skill(Intent.TIMER_SET, "Start a countdown timer. Convert the spoken duration to seconds. "
          "To change the length of a timer that is running, call this again: it replaces it.",
          TimerArgs, timer_set),
    Skill(Intent.TIMER_CANCEL, "Cancel (stop) a running timer: the latest one, one by name, "
          "or all.", TimerCancelArgs, timer_cancel),
    Skill(Intent.TIMER_SHOW, "Say how long is left on the running timers.",
          TimerShowArgs, timer_show),
]  # fmt: skip
