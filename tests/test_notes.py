"""Notes, lists, reminders, spoken times, and Clock timers."""

from __future__ import annotations

import asyncio
import datetime as dt
from pathlib import Path

import pytest

from tommy.brain import Brain
from tommy.brain.tuned import TunedBrain
from tommy.intents import Intent
from tommy.notes import NoteStore
from tommy.skills import default_registry, macos, reminders
from tommy.skills.base import SkillContext, TakingNotes
from tommy.skills.notes import own_words
from tommy.telemetry.trace import TurnTrace
from tommy.when import parse_when, say_when

NOW = dt.datetime(2026, 12, 16, 10, 0)  # a Wednesday


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("tomorrow at 5", "2026-12-17 17:00"),
        ("tomorrow at 9", "2026-12-17 09:00"),
        ("tomorrow morning", "2026-12-17 09:00"),
        ("5 p.m. tomorrow", "2026-12-17 17:00"),
        ("tomorrow at five thirty", "2026-12-17 17:30"),
        ("tomorrow at half past six", "2026-12-17 18:30"),
        ("at 11", "2026-12-16 11:00"),
        ("at 9", "2026-12-16 21:00"),
        ("at 9 am", "2026-12-17 09:00"),
        ("at 5:45 PM", "2026-12-16 17:45"),
        ("quarter to one", "2026-12-16 12:45"),
        ("tonight", "2026-12-16 20:00"),
        ("tonight at 9", "2026-12-16 21:00"),
        ("this evening", "2026-12-16 18:00"),
        ("at noon", "2026-12-16 12:00"),
        ("on Friday", "2026-12-18 09:00"),
        ("next Wednesday at 3", "2026-12-23 15:00"),
        ("Friday evening at 7", "2026-12-18 19:00"),
        ("on the 20th", "2026-12-20 09:00"),
        ("on the 3rd at 10", "2027-01-03 10:00"),
        ("December 20th at 4", "2026-12-20 16:00"),
        ("5 January", "2027-01-05 09:00"),
        ("the day after tomorrow at 8", "2026-12-18 08:00"),
        ("in two hours", "2026-12-16 12:00"),
        ("in 3 days", "2026-12-19 10:00"),
        ("in a week", "2026-12-23 10:00"),
    ],
)
def test_spoken_times(said: str, expected: str) -> None:
    assert str(parse_when(said, NOW)) == f"{expected}:00"


@pytest.mark.parametrize("said", ["", "later", "soon", "at 45", "today at 8 am", "the purple one"])
def test_unclear_times_are_not_guessed(said: str) -> None:
    assert parse_when(said, NOW) is None


def test_times_are_said_back() -> None:
    assert say_when(dt.datetime(2026, 12, 17, 17, 0), NOW) == "tomorrow at 5 PM"
    assert say_when(dt.datetime(2026, 12, 18, 9, 5), NOW) == "on Friday at 9:05 AM"
    assert say_when(dt.datetime(2027, 1, 5, 0, 30), NOW) == "on Tuesday, 5 January at 12:30 AM"


def test_notes_keep_the_users_own_words() -> None:
    heard = "Jot down that the Wi-Fi guy's coming on Friday."
    assert own_words(heard, "the wi-fi guy's") == "The Wi-Fi guy's coming on Friday"
    assert own_words(heard, "a plumber visits") == heard.rstrip(".")  # never lose a note


def test_notes_survive_a_restart_and_are_private(tmp_path: Path) -> None:
    path = tmp_path / "deep" / "notes.db"
    NoteStore(path).add("100% sure")
    again = NoteStore(path)
    assert [n.text for n in again.all()] == ["100% sure"]
    assert again.search("0% s") and not again.search("_")
    assert path.stat().st_mode & 0o077 == 0


async def run(ctx: SkillContext, intent: Intent, **args: object) -> str:
    return (await default_registry().get(intent).run(args, ctx)).speech


async def test_lists_can_be_filled_read_and_ticked_off() -> None:
    ctx = SkillContext()
    said = await run(ctx, Intent.LIST_ADD, items="milk, eggs and bread", list="my grocery list")
    assert said == "Added milk and eggs and bread."
    assert await run(ctx, Intent.NOTE_SHOW, what="list", about="shopping") == "milk. eggs. bread."
    await run(ctx, Intent.NOTE_REMOVE, what="list", about="milk")
    assert await run(ctx, Intent.NOTE_SHOW, what="list", about="shopping list") == "eggs. bread."
    assert await run(ctx, Intent.NOTE_SHOW, what="notes") == "You have no notes."
    for n in range(6):
        ctx.notes.add(f"note {n}")
    assert (await run(ctx, Intent.NOTE_SHOW, what="notes")).endswith("note 2. And 2 more.")


async def test_reminders_go_to_the_mac_without_waiting(mac_calls: list[tuple[str, ...]]) -> None:
    ctx = SkillContext()
    said = await run(ctx, Intent.REMINDER_ADD, task='call "the" bank', when="tomorrow at 5")
    assert said == "Okay, tomorrow at 5 PM."
    assert mac_calls == []  # answered first
    await ctx.finish_background()
    due = dt.date.today() + dt.timedelta(days=1)
    assert mac_calls[0][3:] == ('Call "the" bank', str(due.year), str(due.month), str(due.day),
                                "61200")  # fmt: skip


async def test_a_reminder_that_fails_to_save_is_not_hidden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def broken(*cmd: str, timeout: float = 10.0) -> str:
        raise macos.CommandError("not allowed")

    monkeypatch.setattr(macos, "run", broken)
    said: list[str] = []
    ctx = SkillContext(announce=said.append)
    await run(ctx, Intent.REMINDER_ADD, task="call mum", when="tomorrow")
    await ctx.finish_background()
    assert said == ["Sorry, I couldn't save your reminder: Call mum."]


async def test_reminders_ask_when_the_time_is_missing_or_unclear() -> None:
    ctx = SkillContext()
    assert (await run(ctx, Intent.REMINDER_ADD, task="call mum")).endswith("?")
    assert (await run(ctx, Intent.REMINDER_ADD, task="call mum", when="later")).endswith("?")
    assert not ctx.background


async def test_reading_and_ticking_off_reminders(monkeypatch: pytest.MonkeyPatch) -> None:
    done: list[str] = []

    async def fake(*cmd: str, timeout: float = 10.0) -> str:
        if len(cmd) > 3:
            done.append(cmd[3])
            return "ok"
        return "-\tBuy stamps\n2030 1 5 61200\tCall the bank"

    monkeypatch.setattr(macos, "run", fake)
    ctx = SkillContext()
    assert (await run(ctx, Intent.NOTE_SHOW, what="reminders")) == (
        "Call the bank, on Saturday, 5 January at 5 PM. Buy stamps."
    )
    assert "Ticked off Call the bank" in await run(
        ctx, Intent.NOTE_REMOVE, what="reminders", about="bank"
    )
    assert done == ["Call the bank"]


@pytest.mark.parametrize(
    ("installed", "label", "chimes", "announced"),
    [
        (True, None, 0, []),  # Clock rings by itself
        (True, "tea", 0, ["Your 1 second tea timer is done."]),
        (False, None, 1, ["Your 1 second timer is done."]),
    ],
)
async def test_timers_use_the_clock_app_or_fall_back(
    monkeypatch: pytest.MonkeyPatch,
    installed: bool,
    label: str | None,
    chimes: int,
    announced: list[str],
) -> None:
    calls: list[str] = []

    async def fake(*cmd: str, timeout: float = 10.0) -> str:
        calls.append(" ".join(cmd[:2]))
        return "Tommy Timer" if installed else ""

    monkeypatch.setattr(macos, "run", fake)
    said: list[str] = []
    await run(SkillContext(announce=said.append), Intent.TIMER_SET, seconds=1, label=label)
    await asyncio.sleep(1.1)
    assert calls.count("shortcuts run") == installed
    assert sum(c.startswith("afplay") for c in calls) == chimes
    assert said == announced


async def test_a_faulty_shortcut_is_only_tried_once(monkeypatch: pytest.MonkeyPatch) -> None:
    tried: list[str] = []

    async def fake(*cmd: str, timeout: float = 10.0) -> str:
        if cmd[:2] == ("shortcuts", "run"):
            tried.append(cmd[2])
            raise macos.CommandError("Please provide a duration for the timer.")
        return "Tommy Timer"

    monkeypatch.setattr(macos, "run", fake)
    monkeypatch.setattr(reminders, "_broken", False)
    said: list[str] = []
    ctx = SkillContext(announce=said.append)
    await run(ctx, Intent.TIMER_SET, seconds=1)
    await asyncio.sleep(0.05)
    await run(ctx, Intent.TIMER_SET, seconds=1)
    await asyncio.sleep(1.2)
    assert tried == ["Tommy Timer"]
    assert len(said) == 2  # both timers still went off


async def test_taking_notes_skips_the_model_and_stays_silent() -> None:
    async def generate(prompt: str):  # type: ignore[no-untyped-def]
        prompts.append(prompt)
        yield "> note_start {}"

    prompts: list[str] = []
    ctx = SkillContext()
    registry = default_registry()
    brain = Brain(registry, ctx, TunedBrain(registry, ctx, generate))

    async def say(text: str) -> str:
        return "".join([c async for c in brain.respond(text, TurnTrace())])

    assert "Go ahead" in await say("Let me dictate a few points")
    assert await say("The launch moves to March.") == ""
    assert await say("Play it safe on pricing") == ""  # not a music command
    assert await say("Okay, I'm done.") == "Saved 2 points."
    assert len(prompts) == 1 and ctx.taking_notes is None
    assert [n.text for n in ctx.notes.all()] == [
        "Play it safe on pricing", "The launch moves to March"]  # fmt: skip

    ctx.taking_notes = TakingNotes(1, last=-1000.0)  # went quiet long ago
    await say("what's the meaning of life")
    assert len(prompts) == 2 and len(ctx.notes.all()) == 2
