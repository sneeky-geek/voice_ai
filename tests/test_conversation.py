"""Conversation-mode phrase checks."""

import time

import pytest

from tommy.conversation import (
    PlaybackWatch,
    is_acknowledgement,
    is_filler,
    says_goodbye,
    strip_wake_phrase,
)
from tommy.intents import Intent
from tommy.skills.base import SkillCall, SkillContext


@pytest.mark.parametrize("text", [
    "thanks", "Thank you.", "thanks tommy", "no thanks", "that's all", "That's it for now.",
    "I'm done", "bye", "goodbye", "stop listening", "go to sleep", "nope", "never mind",
    "ok thanks", "nothing else",
])  # fmt: skip
def test_goodbyes(text: str) -> None:
    assert says_goodbye(text)


@pytest.mark.parametrize("text", [
    "thanks, now play coldplay", "open chrome", "that's all the songs?", "play bye bye bye",
    "no, play the other one", "stop the music",
])  # fmt: skip
def test_requests_are_not_goodbyes(text: str) -> None:
    assert not says_goodbye(text)


def test_filler() -> None:
    assert is_filler("Hmm.") and is_filler("um, uh") and not is_filler("um play coldplay")


def test_strip_wake_phrase() -> None:
    assert strip_wake_phrase("Hey Jarvis, play coldplay") == "Play coldplay"
    assert strip_wake_phrase("hey tommy open chrome") == "Open chrome"
    assert strip_wake_phrase("play hey jude") == "play hey jude"


def test_playback_watch_sees_the_latest_turn_only() -> None:
    ctx = SkillContext()
    watch = PlaybackWatch(ctx)
    ctx.calls.append(SkillCall(Intent.PLAY, {"query": "coldplay"}))
    assert watch() is True
    assert watch() is False  # cleared
    ctx.calls.append(SkillCall(Intent.OPEN_APP, {"app": "Notes"}))
    assert watch() is False


def test_music_already_playing_also_counts() -> None:
    """A song set off the wake word; Tommy then took the lyrics for the user."""
    ctx = SkillContext()
    watch = PlaybackWatch(ctx, music_now=lambda: "playing Hum by The Weeknd", every_s=0.01)
    deadline = time.monotonic() + 2
    while not watch() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert watch() is True
    assert ctx.now_playing == "playing Hum by The Weeknd"  # the model is told, too


@pytest.mark.parametrize("text", ["Okay.", "Cool.", "Great, got it.", "Mm, okay, perfect."])
def test_acknowledgements(text: str) -> None:
    assert is_acknowledgement(text)


@pytest.mark.parametrize("text", ["Okay, open Gmail", "right click", "good morning", "no"])
def test_requests_are_not_acknowledgements(text: str) -> None:
    assert not is_acknowledgement(text)
