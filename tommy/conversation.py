"""Conversation mode: keep talking without repeating the wake word.

After Tommy replies it keeps listening for a few seconds, like a person waiting to see
if you have anything else. The conversation ends when you go quiet, say you're done
("thanks", "that's all", "bye"), or when music or a video starts (the mic would hear it
as you; say the wake word to talk over it).
"""

from __future__ import annotations

import logging
import re
import subprocess
import threading
import time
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


log = logging.getLogger(__name__)


_SPOTIFY_NOW = """
if application "Spotify" is running then
  tell application "Spotify"
    if player state is stopped then return ""
    return (player state as string) & tab & name of current track & tab & artist of current track
  end tell
end if
return ""
"""


def spotify_now() -> str:
    """'playing Blinding Lights by The Weeknd', 'paused …', or '' if Spotify is stopped or
    closed. Never starts Spotify just to ask. About 0.2 s."""
    try:
        out = subprocess.run(["osascript", "-e", _SPOTIFY_NOW], capture_output=True,
                             text=True, timeout=3).stdout.strip()  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return ""
    state, _, rest = out.partition("\t")
    song, _, artist = rest.partition("\t")
    if state not in ("playing", "paused") or not song:
        return ""
    return f"{state} {song} by {artist}" if artist else f"{state} {song}"


class PlaybackWatch:
    """Tells the voice loop whether sound is playing: music or a video this turn started,
    or music that was already playing. The second matters too: a song can set off the wake
    word, and if Tommy then waits for a follow-up, it takes the lyrics for the user.

    ``music_now`` (e.g. "playing Blinding Lights by The Weeknd") is checked every ``every_s``
    seconds in the background, because one check takes about 0.2 s and the answer is
    needed the moment a reply ends. It also goes in ``ctx.now_playing`` for the model.
    """

    def __init__(
        self,
        ctx: SkillContext,
        music_now: Callable[[], str] | None = None,
        every_s: float = 2.0,
    ) -> None:
        self._ctx = ctx
        self._playing = False
        if music_now is not None:
            threading.Thread(target=self._poll, args=(music_now, every_s), daemon=True,
                             name="playback-watch").start()  # fmt: skip

    def _poll(self, music_now: Callable[[], str], every_s: float) -> None:
        while True:
            try:
                now = music_now()
                self._ctx.now_playing = now
                self._playing = now.startswith("playing")
            except Exception:  # never let a failed check stop the watch
                log.exception("couldn't check whether music is playing")
            time.sleep(every_s)

    def __call__(self) -> bool:
        started = any(c.intent in STARTS_PLAYBACK for c in self._ctx.calls)
        self._ctx.calls.clear()  # live mode only needs the latest turn's calls
        return started or self._playing


StartedPlayback = Callable[[], bool]
