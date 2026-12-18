"""System skills: apps, volume, the time."""

from __future__ import annotations

import logging
import time
from typing import Literal

from pydantic import Field

from tommy.intents import Intent
from tommy.skills import macos
from tommy.skills.base import Skill, SkillArgs, SkillContext, SkillResult
from tommy.skills.sites import resolve_site

log = logging.getLogger(__name__)


class AppArgs(SkillArgs):
    app: str = Field(description="App name as the user said it, e.g. 'chrome', 'notes', 'spotify'")


async def open_app(args: AppArgs, ctx: SkillContext) -> SkillResult:
    name = macos.resolve_app(args.app)
    if name is None and (site := resolve_site(args.app)):
        # "Open the YouTube app": there isn't one on this Mac, but the website will do.
        await macos.open_url(site)
        return SkillResult(f"Opening {args.app.removesuffix(' app')} in Chrome.")
    if name is None and _looks_like_website(args.app):
        # Models sometimes send "linkedin.com" here; open the site instead of failing.
        await macos.open_url(args.app)
        return SkillResult(f"Opening {args.app.split('://')[-1].removeprefix('www.')}.")
    if name is None:
        return SkillResult(f"I couldn't find an app called {args.app}.", ok=False)
    await macos.open_app(name)
    return SkillResult(f"Opening {name}.")


def _looks_like_website(text: str) -> bool:
    t = text.strip().lower()
    return " " not in t and ("://" in t or "." in t.split("/")[0])


async def quit_app(args: AppArgs, ctx: SkillContext) -> SkillResult:
    name = macos.resolve_app(args.app)
    if name is None:
        return SkillResult(f"I couldn't find an app called {args.app}.", ok=False)
    await macos.quit_app(name)
    return SkillResult(f"Closed {name}.")


class VolumeSetArgs(SkillArgs):
    level: int = Field(ge=0, le=100, description="Output volume percent, 0-100")


class VolumeChangeArgs(SkillArgs):
    direction: Literal["up", "down"]
    step: int | None = Field(default=None, ge=1, le=100, description="Percent to change by")


class MuteArgs(SkillArgs):
    muted: bool = Field(description="true to mute, false to unmute")


async def _get_volume() -> int:
    return int(await macos.osascript("output volume of (get volume settings)"))


async def _set_volume(level: int) -> None:
    await macos.osascript(f"set volume output volume {max(0, min(100, level))}")


async def volume_set(args: VolumeSetArgs, ctx: SkillContext) -> SkillResult:
    await _set_volume(args.level)
    return SkillResult(f"Volume {args.level} percent.")


async def volume_change(args: VolumeChangeArgs, ctx: SkillContext) -> SkillResult:
    step = args.step or 10
    level = await _get_volume() + (step if args.direction == "up" else -step)
    level = max(0, min(100, level))
    await _set_volume(level)
    return SkillResult(f"Volume {level} percent.")


async def mute(args: MuteArgs, ctx: SkillContext) -> SkillResult:
    state = "with" if args.muted else "without"
    await macos.osascript(f"set volume {state} output muted")
    return SkillResult("Muted." if args.muted else "Unmuted.")


class ClockArgs(SkillArgs):
    show: Literal["time", "date"] = "time"


async def clock(args: ClockArgs, ctx: SkillContext) -> SkillResult:
    now = time.localtime()
    if args.show == "date":
        return SkillResult(f"It's {time.strftime('%A, %B', now)} {now.tm_mday}.")
    return SkillResult(f"It's {now.tm_hour % 12 or 12}:{time.strftime('%M %p', now)}.")


SKILLS = [
    Skill(Intent.OPEN_APP, "Open (launch) a Mac application. Call only when the user says to open, "
          "launch or start an app by name, never as a stand-in for something else they asked "
          "(such as sending a message). Not for websites: use web_open_url.", AppArgs, open_app),
    Skill(Intent.QUIT_APP, "Quit a running Mac application.", AppArgs, quit_app),
    Skill(Intent.VOLUME_SET, "Set the Mac's output volume to an exact percent.",
          VolumeSetArgs, volume_set),
    Skill(Intent.VOLUME_CHANGE, "Turn the Mac's volume up or down (default 10 percent). Call "
          "for 'louder', 'quieter', 'turn it up/down'.", VolumeChangeArgs, volume_change),
    Skill(Intent.MUTE, "Mute or unmute the Mac's sound output.", MuteArgs, mute),
    Skill(Intent.CLOCK, "", ClockArgs, clock, expose_to_llm=False),
]  # fmt: skip
