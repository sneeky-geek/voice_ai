"""Timers: start, change, cancel, how long is left, and surviving a restart."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest

from tommy import timers
from tommy.intents import Intent
from tommy.notes import NoteStore
from tommy.skills import default_registry, macos
from tommy.skills.base import SkillContext
from tommy.skills.timers import CORRECTION_WINDOW_S


@pytest.fixture
def shown(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Notifications shown, instead of really showing them."""
    texts: list[str] = []

    async def fake(*cmd: str, timeout: float = 10.0) -> str:
        texts.append(cmd[-1])
        return ""

    monkeypatch.setattr(macos, "run", fake)
    return texts


async def run(ctx: SkillContext, intent: Intent, heard: str = "", **args: object) -> str:
    ctx.heard = heard
    return (await default_registry().get(intent).run(args, ctx)).speech


def age(ctx: SkillContext, seconds: float) -> None:
    """Pretend every running timer started ``seconds`` ago."""
    for t in ctx.timers.running.values():
        t.started -= seconds


async def test_a_timer_rings_with_a_notification_and_says_its_name(shown: list[str]) -> None:
    said: list[str] = []
    ctx = SkillContext(announce=said.append)
    assert (
        await run(ctx, Intent.TIMER_SET, seconds=1, label="tea")
        == "1 second tea timer, starting now."
    )
    await asyncio.sleep(1.1)
    assert said == shown == ["Your 1 second tea timer is done."]
    assert not ctx.timers.running and not ctx.notes.timers()


async def test_a_correction_changes_the_timer_instead_of_adding_one(shown: list[str]) -> None:
    ctx = SkillContext()
    await run(ctx, Intent.TIMER_SET, "set a timer for 5 minutes", seconds=300)
    reply = await run(ctx, Intent.TIMER_SET, "sorry, make it 15", seconds=900)
    assert reply == "Changed your timer to 15 minutes."
    assert [t.seconds for t in ctx.timers.running.values()] == [900]
    assert [t.seconds for t in ctx.notes.timers()] == [900]

    age(ctx, CORRECTION_WINDOW_S + 1)  # later, a plain new timer is a second one
    await run(ctx, Intent.TIMER_SET, "set a timer for 10 minutes", seconds=600)
    assert sorted(t.seconds for t in ctx.timers.running.values()) == [600, 900]
    age(ctx, CORRECTION_WINDOW_S + 1)  # but "I meant" still changes the latest
    assert await run(ctx, Intent.TIMER_SET, "no I meant 20", seconds=1200) == (
        "Changed your timer to 20 minutes."
    )
    assert sorted(t.seconds for t in ctx.timers.running.values()) == [900, 1200]
    for t in list(ctx.timers.running.values()):
        ctx.timers.stop(ctx, t)


async def test_another_timer_and_new_names_are_kept_apart(shown: list[str]) -> None:
    ctx = SkillContext()
    await run(ctx, Intent.TIMER_SET, "pasta timer 10 minutes", seconds=600, label="pasta")
    await run(ctx, Intent.TIMER_SET, "and another for 3 minutes", seconds=180)
    await run(ctx, Intent.TIMER_SET, "tea timer 4 minutes", seconds=240, label="tea")
    assert len(ctx.timers.running) == 3
    reply = await run(ctx, Intent.TIMER_SET, "change the pasta timer to 12 minutes",
                      seconds=720, label="pasta")  # fmt: skip
    assert reply == "Changed your pasta timer to 12 minutes."
    assert sorted(t.seconds for t in ctx.timers.running.values()) == [180, 240, 720]
    for t in list(ctx.timers.running.values()):
        ctx.timers.stop(ctx, t)


async def test_timers_can_be_cancelled_and_checked(shown: list[str]) -> None:
    ctx = SkillContext()
    assert await run(ctx, Intent.TIMER_CANCEL) == "There's no timer running."
    assert await run(ctx, Intent.TIMER_SHOW) == "No timers running."
    await run(ctx, Intent.TIMER_SET, seconds=600, label="pasta")
    age(ctx, CORRECTION_WINDOW_S + 1)
    await run(ctx, Intent.TIMER_SET, seconds=95)
    assert await run(ctx, Intent.TIMER_SHOW) == (
        "1 minute and 40 seconds left on your timer. 10 minutes left on your pasta timer."
    )
    assert (
        await run(ctx, Intent.TIMER_SHOW, label="pasta") == "10 minutes left on your pasta timer."
    )
    assert await run(ctx, Intent.TIMER_CANCEL, label="tea") == "There's no tea timer running."
    assert await run(ctx, Intent.TIMER_CANCEL) == "Cancelled your 1 minute and 35 seconds timer."
    await run(ctx, Intent.TIMER_SET, seconds=60)
    assert await run(ctx, Intent.TIMER_CANCEL, all=True) == "Cancelled all 2 timers."
    assert not ctx.timers.running and not ctx.notes.timers()
    await asyncio.sleep(0)
    assert shown == []  # cancelled timers never ring


async def test_timers_survive_a_restart(shown: list[str], tmp_path: Path) -> None:
    store = NoteStore(tmp_path / "notes.db")
    store.add_timer("pasta", 600, time.time() + 1)
    store.add_timer("tea", 240, time.time() - 60)  # went off while Tommy was closed
    store.add_timer("", 60, time.time() - 3600)  # long ago: not worth mentioning
    said: list[str] = []
    ctx = SkillContext(announce=said.append, notes=NoteStore(tmp_path / "notes.db"))
    timers.restore(ctx)
    assert said == ["While I was off, your 4 minutes tea timer went off."]
    assert [t.label for t in ctx.timers.running.values()] == ["pasta"]
    await asyncio.sleep(1.1)
    assert said[-1] == "Your 10 minutes pasta timer is done."
    assert ctx.notes.timers() == []


@pytest.mark.parametrize(
    ("seconds", "said"),
    [(5, "5 seconds"), (61, "1 minute"), (95, "1 minute and 40 seconds"),
     (599.4, "10 minutes"), (3725, "1 hour and 2 minutes")],
)  # fmt: skip
def test_time_left_is_rounded_the_way_people_say_it(seconds: float, said: str) -> None:
    assert timers.left(seconds) == said
