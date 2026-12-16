"""Conversation mode: keep talking without repeating the wake word.

After Tommy replies it keeps listening for a few seconds, like a person waiting to see
if you have anything else. The conversation ends when you go quiet, say you're done
("thanks", "that's all", "bye"), or when music or a video starts (the mic would hear it
as you; say the wake word to talk over it).
"""

from __future__ import annotations

import re
from collections.abc import Callable

from tommy.intents import Intent
from tommy.skills.base import SkillContext

# Actions after which sound plays from the speakers: stop listening so Tommy doesn't
# take the music for the user.
STARTS_PLAYBACK = frozenset({
    Intent.PLAY, Intent.RESUME, Intent.NEXT, Intent.PREVIOUS, Intent.YOUTUBE_PLAY,
})  # fmt: skip

_DONE = re.compile(
    r"^(?:ok(?:ay)?[, ]+)?(?:"
    r"(?:no[, ]+)?thanks?(?: you)?(?: so much| a lot)?(?: tommy| jarvis)?|cheers|"
    r"that'?s (?:all|it|everything)(?: for now)?|i'?m (?:done|good|all set)|"
    r"(?:good)?bye(?: bye)?|see you|go to sleep|stop listening|nothing(?: else)?|"
    r"no(?:pe)?(?:,? that'?s (?:all|it))?|never ?mind"
    r")(?:[, ]+(?:tommy|jarvis))?[.!]*$"
)
_ACK = re.compile(
    r"^(?:(?:ok(?:ay)?|cool|al ?right|all right|great|nice|good|perfect|awesome|amazing|got it"
    r"|gotcha|i see|right|sure|ye(?:s|ah|p)|yup|fine|sounds good|very|wow|oh|and|that'?s"
    r"|h?mm+|um+|uh+)"
    r"[,.! ]*)+$"
)
_FILLER_ONLY = re.compile(r"^(?:\s*(?:um+|uh+|er+|erm|hmm+|mm+|ah+|oh)[,.!?]*)+\s*$")
_WAKE_PREFIX = re.compile(r"^\s*(?:hey|hi|ok(?:ay)?)[,]?\s+(?:tommy|jarvis)[,.!?]?\s*", re.I)


def says_goodbye(text: str) -> bool:
    """The user is wrapping up ("thanks", "that's all", "bye")."""
    return bool(_DONE.match(text.strip().lower()))


def is_acknowledgement(text: str) -> bool:
    """Only "okay", "cool", "got it": the user heard Tommy and wants nothing done."""
    return bool(_ACK.match(text.strip().lower()))


def is_filler(text: str) -> bool:
    """Only "um", "hmm"…: background noise or a thinking sound, not a request."""
    return bool(_FILLER_ONLY.match(text.lower()))


def strip_wake_phrase(text: str) -> str:
    """'Hey Jarvis, play coldplay' said mid-conversation -> 'play coldplay'."""
    rest = _WAKE_PREFIX.sub("", text, count=1)
    return rest[:1].upper() + rest[1:] if rest and rest != text else rest


class PlaybackWatch:
    """Tells the voice loop whether the last turn started music or a video."""

    def __init__(self, ctx: SkillContext) -> None:
        self._ctx = ctx

    def __call__(self) -> bool:
        started = any(c.intent in STARTS_PLAYBACK for c in self._ctx.calls)
        self._ctx.calls.clear()  # live mode only needs the latest turn's calls
        return started


StartedPlayback = Callable[[], bool]
