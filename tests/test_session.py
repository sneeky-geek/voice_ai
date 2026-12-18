"""What the model is told about the moment ("Now:", "Earlier:") and what Tommy did."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from test_local_brain import FakeOllama, chunk

from tommy import session
from tommy.brain.compact import render_prompt
from tommy.brain.local import MAX_TURNS, LocalBrain
from tommy.intents import Intent
from tommy.mlx_thread import on_mlx_thread
from tommy.notes import Action, NoteStore
from tommy.skills import default_registry
from tommy.skills.base import SkillContext
from tommy.skills.history import find
from tommy.telemetry.trace import TurnTrace


def act(intent: str, said: str, heard: str = "", ago_s: float = 60) -> Action:
    return Action(time.time() - ago_s, intent, said, heard)


@pytest.mark.parametrize(
    ("intent", "said", "heard", "did"),
    [
        ("media.play", "Playing Blinding Lights by The Weeknd.", "",
         "played Blinding Lights by The Weeknd"),
        ("system.open_app", "Opening Google Chrome.", "", "opened Google Chrome"),
        ("media.youtube_search", "Here are YouTube results for MrBeast.", "",
         "searched YouTube for MrBeast"),
        ("timer.set", "12 minutes pasta timer, starting now.", "",
         "started a 12 minutes pasta timer"),
        ("note.add", "Noted.", "Note that I parked on level 3.",
         'noted "Note that I parked on level 3"'),
        ("timer.set", "Changed your timer to 15 minutes.", "", "changed your timer to 15 minutes"),
    ],
)  # fmt: skip
def test_what_tommy_said_becomes_what_it_did(intent: str, said: str, heard: str, did: str) -> None:
    assert session.did(Action(0, intent, said, heard)) == did


def test_the_now_line_names_whats_going_on() -> None:
    assert session.format_now() == ""
    line = session.format_now(
        "playing Hum by The Weeknd",
        [("pasta timer", "9 minutes")],
        {"shopping": ["coffee", "bananas", "oats", "rice", "eggs", "tea", "jam"]},
        taking_notes=True,
    )
    assert line == (
        "Now: Spotify playing Hum by The Weeknd; pasta timer, 9 minutes left; shopping list: "
        "coffee, bananas, oats, rice, eggs, tea and 1 more; taking notes."
    )


async def test_now_line_comes_from_the_live_state() -> None:
    ctx = SkillContext(now_playing="paused Barsaat by Banjaare")
    ctx.notes.add("oats", "shopping")
    ctx.timers.start(ctx, "pasta", 600, time.time() + 600)
    assert session.now_line(ctx) == (
        "Now: Spotify paused Barsaat by Banjaare; pasta timer, 10 minutes left; "
        "shopping list: oats."
    )
    for t in list(ctx.timers.running.values()):
        ctx.timers.stop(ctx, t)


def test_only_the_newest_turn_of_the_tuned_prompt_gets_the_now_line() -> None:
    from tommy.brain.compact import Turn

    p = render_prompt([Turn("a", "Hi.")], "pause it", "Monday", "Now: Spotify playing Hum.")
    assert p.count("[Now:") == 1 and "pause it\n[Now: Spotify playing Hum.]<|im_end|>" in p
    assert "[Now" not in render_prompt([], "pause it", "Monday")


async def test_skills_are_logged_but_questions_are_not() -> None:
    ctx = SkillContext()
    ctx.heard = "add oats to my shopping list"
    reg = default_registry()
    await reg.get(Intent.LIST_ADD).run({"items": "oats", "list": "shopping"}, ctx)
    await reg.get(Intent.NOTE_SHOW).run({"what": "list", "about": "shopping"}, ctx)
    [logged] = ctx.notes.actions(0)
    assert (logged.intent, logged.said, logged.heard) == (
        "list.add",
        "Added oats.",
        "add oats to my shopping list",
    )


def test_history_finds_the_kind_of_thing_asked_about() -> None:
    log = [
        act("media.play", "Playing Blinding Lights by The Weeknd.", ago_s=3600),
        act("media.youtube_search", "Here are YouTube results for MrBeast.", ago_s=1800),
        act("media.play", "Playing Barsaat by Banjaare.", ago_s=600),
        act("timer.set", "8 minutes timer, starting now.", ago_s=300),
    ]
    assert [a.said for a in find(log, "song")] == [
        "Playing Barsaat by Banjaare.",
        "Playing Blinding Lights by The Weeknd.",
    ]
    assert [a.intent for a in find(log, "video")] == ["media.youtube_search"]
    assert [a.said for a in find(log, "weeknd")] == ["Playing Blinding Lights by The Weeknd."]
    assert len(find(log, None)) == 4


async def test_history_says_when() -> None:
    ctx = SkillContext()
    reg = default_registry()
    assert (await reg.get(Intent.HISTORY).run({}, ctx)).speech == "I haven't done anything yet."
    at = time.time() - 120
    ctx.notes.add_action("media.play", "Playing Hum by The Weeknd.", "play hum", at=at)
    said = (await reg.get(Intent.HISTORY).run({"about": "song"}, ctx)).speech
    assert said == f"At {session.clock(at)}, I played Hum by The Weeknd."


def brain_with_log() -> tuple[LocalBrain, FakeOllama, SkillContext]:
    ctx = SkillContext(dry_run=True)
    ctx.notes.add_action("media.play", "Playing Hum by The Weeknd.", "play hum",
                         at=time.time() - 3000)  # fmt: skip
    client = FakeOllama(*[[chunk("ok")] for _ in range(30)])
    brain = LocalBrain(default_registry(), ctx, model="m", client=client)  # type: ignore[arg-type]
    return brain, client, ctx


async def say(brain: LocalBrain, text: str) -> None:
    async for _ in brain.respond(text, TurnTrace()):
        pass


async def test_a_new_conversation_starts_with_what_was_done_earlier() -> None:
    brain, client, _ = brain_with_log()
    await say(brain, "what was I listening to")
    first = client.requests[-1]["messages"][1]["content"]
    assert first.startswith("what was I listening to\n\n[")
    assert first.endswith(
        "[Earlier: played Hum by The Weeknd (" + session.clock(time.time() - 3000) + ").]"
    )
    await say(brain, "and before that")
    assert "Earlier" not in client.requests[-1]["messages"][-1]["content"]  # said once


async def test_dropped_turns_are_remembered_as_earlier() -> None:
    brain, client, ctx = brain_with_log()
    for i in range(MAX_TURNS + 1):  # the last one makes it drop the older half
        if i == 3:  # an action in a turn that will be dropped
            ctx.notes.add_action("system.open_app", "Opening Slack.", "open slack")
            time.sleep(0.01)
        await say(brain, f"turn {i}")
        time.sleep(0.01)
    users = [m for m in client.requests[-1]["messages"] if m["role"] == "user"]
    assert len(users) == MAX_TURNS // 2 + 1
    assert "opened Slack" in users[0]["content"] and "played Hum" in users[0]["content"]


def test_speech_to_text_expects_list_items_timer_names_and_recent_songs() -> None:
    ctx = SkillContext()
    ctx.notes.add("oats", "shopping")
    ctx.notes.add_action("media.play", "Playing Blinding Lights by The Weeknd.", "play it")
    assert session.stt_hints(ctx) == "oats, Blinding Lights by The Weeknd."


@pytest.mark.parametrize(
    ("reply", "spoken"),
    [
        ("Why did the bicycle fall over? Because it was two-tired!\n\nNow: A joke about a bike.",
         "Why did the bicycle fall over? Because it was two-tired!"),
        ("Taking notes.\n\nEarlier: I started taking notes.", "Taking notes."),
        ("Sure.\n[Saturday 19 December, 2 AM]", "Sure."),
        ("Line one.\nLine two is fine.", "Line one.\nLine two is fine."),
        ("Right now it's sunny.", "Right now it's sunny."),
        ("Okay.\nNo", "Okay.\nNo"),
        ("Earlier: I showed you your notes. Now: no events.", ""),
        ("Now", "Now"),
    ],
)  # fmt: skip
@pytest.mark.parametrize("size", [1, 3, 7, 100])  # however the model's stream is cut up
def test_copied_context_lines_are_never_spoken(reply: str, spoken: str, size: int) -> None:
    guard = session.EchoGuard()
    out = "".join(guard.feed(reply[i : i + size]) for i in range(0, len(reply), size))
    out += guard.finish()
    assert out.rstrip() == spoken and guard.kept.rstrip() == spoken


async def test_speech_to_text_hints_work_from_another_thread(tmp_path: Path) -> None:
    """Whisper asks for its hints on its own thread (this crashed at start-up once)."""
    import asyncio

    ctx = SkillContext(notes=NoteStore(tmp_path / "notes.db"))
    ctx.notes.add("oats", "shopping")
    assert await asyncio.to_thread(session.stt_hints, ctx) == "oats."
    assert await asyncio.to_thread(on_mlx_thread(session.stt_hints), ctx) == "oats."
