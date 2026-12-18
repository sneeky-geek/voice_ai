"""Running countdown timers, kept by Tommy so they can be listed, changed and cancelled.

The Mac's Clock app can start a timer from Shortcuts but offers no way to stop or change
one, so "no, make it 15" used to leave two timers running. Each timer here is an asyncio
task plus a row in the notes database: if Tommy restarts, the timer still goes off.
When one ends, Tommy shows a notification with a chime and says which timer it was.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tommy.skills.base import SkillContext

log = logging.getLogger(__name__)

CHIME = "/System/Library/Sounds/Glass.aiff"
MISSED_WITHIN_S = 15 * 60  # timers that ended while Tommy was off: mention recent ones

_NOTIFY = """
on run argv
  display notification (item 1 of argv) with title "Tommy" sound name "Glass"
end run
"""


def describe_duration(seconds: int) -> str:
    parts = []
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    for value, unit in ((hours, "hour"), (minutes, "minute"), (secs, "second")):
        if value:
            parts.append(f"{value} {unit}{'s' if value != 1 else ''}")
    return " and ".join(parts) or "0 seconds"


def left(seconds: float) -> str:
    """Time left, rounded the way people say it."""
    s = max(1, round(seconds))
    if s >= 120:
        s = round(s / 60) * 60  # whole minutes
    elif s > 60:
        s = round(s / 10) * 10
    return describe_duration(s)


@dataclass
class Timer:
    id: int
    label: str  # "" when unnamed
    seconds: int
    ends: float  # time.time()
    started: float  # time.monotonic(), for "no, make it 15"
    task: asyncio.Task[None] | None = None

    @property
    def name(self) -> str:
        return f"{self.label} timer" if self.label else "timer"

    @property
    def spoken(self) -> str:
        return f"{describe_duration(self.seconds)} {self.name}"


class Timers:
    """The running timers. One per app; each test gets its own through its SkillContext."""

    def __init__(self) -> None:
        self.running: dict[int, Timer] = {}

    def newest(self) -> Timer | None:
        return max(self.running.values(), key=lambda t: t.started, default=None)

    def matching(self, label: str | None) -> list[Timer]:
        timers = sorted(self.running.values(), key=lambda t: t.ends)
        if not label:
            return timers
        words = set(label.lower().replace("timer", "").split())
        return [t for t in timers if words & set(t.label.lower().split())]

    def start(
        self, ctx: SkillContext, label: str, seconds: int, ends: float, saved_id: int = 0
    ) -> Timer:
        timer_id = saved_id or ctx.notes.add_timer(label, seconds, ends)
        timer = Timer(timer_id, label, seconds, ends, time.monotonic())
        timer.task = asyncio.get_running_loop().create_task(self._ring(ctx, timer))
        self.running[timer_id] = timer
        return timer

    def stop(self, ctx: SkillContext, timer: Timer) -> None:
        if timer.task:
            timer.task.cancel()
        self.running.pop(timer.id, None)
        ctx.notes.end_timer(timer.id)

    async def _ring(self, ctx: SkillContext, timer: Timer) -> None:
        from tommy.skills import macos  # here: tommy.skills imports this module

        await asyncio.sleep(max(0.0, timer.ends - time.time()))
        self.running.pop(timer.id, None)
        ctx.notes.end_timer(timer.id)
        log.info("%s done", timer.name)
        text = f"Your {timer.spoken} is done."
        try:
            await macos.run("osascript", "-e", _NOTIFY, text)
        except Exception:
            log.exception("couldn't show the notification; chiming instead")
            await macos.run("afplay", CHIME)
        if ctx.announce:
            ctx.announce(text)


def restore(ctx: SkillContext) -> None:
    """Start again the timers that were running when Tommy last quit."""
    now = time.time()
    missed = []
    for saved in ctx.notes.timers():
        if saved.ends > now:
            ctx.timers.start(ctx, saved.label, saved.seconds, saved.ends, saved_id=saved.id)
            continue
        ctx.notes.end_timer(saved.id)
        if now - saved.ends < MISSED_WITHIN_S:
            missed.append(Timer(saved.id, saved.label, saved.seconds, saved.ends, 0.0).spoken)
    if missed and ctx.announce:
        ctx.announce(f"While I was off, your {' and '.join(missed)} went off.")
