"""End-of-turn detection: decides when the user has started and finished talking.

Feed it one VAD probability per frame. It reports:
- SPEECH_STARTED once enough consecutive speech frames are seen,
- TURN_ENDED after speech followed by a pause that ends the turn (below),
- NO_SPEECH if nothing is said before the timeout,
- TURN_ENDED (truncated) if the utterance hits the max length.

When does a pause end the turn?
- Silence mode (no `turn_complete` callback): after `silence_ms` of silence.
- Smart mode (with a callback, e.g. the Smart Turn model): at the first short pause
  (`pause_ms`) and again every `recheck_ms` while the pause lasts, ask the callback for
  the probability that the user has finished. End the turn when it says so, or after
  `max_silence_ms` of silence whatever it says. Finished sentences end quickly; a
  mid-sentence pause ("play the song from… um…") keeps listening.

`hold(ms)` re-opens a turn that just ended: wait up to `ms` for the user to carry on
(used when the transcript ends on an unfinished word like "from" or "and").

Pure logic with no audio or models, so it is fully unit-tested.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum


class EndpointKind(StrEnum):
    SPEECH_STARTED = "speech_started"
    TURN_ENDED = "turn_ended"
    NO_SPEECH = "no_speech"


@dataclass(frozen=True)
class EndpointEvent:
    kind: EndpointKind
    # For TURN_ENDED: capture time of the last frame that contained speech. This is
    # when the user actually stopped talking, which is where latency is measured from.
    last_speech_ns: int | None = None
    truncated: bool = False


class Endpointer:
    def __init__(
        self,
        *,
        frame_ms: int,
        threshold: float = 0.5,
        min_speech_ms: int = 160,
        silence_ms: int = 400,
        no_speech_timeout_ms: int = 5000,
        max_utterance_ms: int = 15_000,
        turn_complete: Callable[[], float] | None = None,
        complete_threshold: float = 0.5,
        pause_ms: int = 240,
        recheck_ms: int = 400,
        max_silence_ms: int = 2000,
        resume_ms: int = 160,
    ) -> None:
        def frames(ms: int) -> int:
            return max(1, math.ceil(ms / frame_ms))

        self._frames_of = frames
        self._threshold = threshold
        self._min_speech = frames(min_speech_ms)
        self._silence = frames(silence_ms)
        self._default_timeout = frames(no_speech_timeout_ms)
        self._timeout = self._default_timeout
        self._max = frames(max_utterance_ms)
        self._turn_complete = turn_complete
        self._complete_threshold = complete_threshold
        self._pause = frames(pause_ms)
        self._recheck = frames(recheck_ms)
        self._max_silence = frames(max_silence_ms)
        # During a pause, speech must last this long to count as the user carrying on, so
        # a single stray frame (a cough, one louder word from a TV) doesn't reset the pause.
        self._resume = frames(resume_ms)
        self.last_complete_prob: float | None = None
        # Why the last turn ended: silence | smart_turn | max_silence | hold_timeout | max_length
        self.end_reason = ""
        self.reset()

    def reset(self, no_speech_timeout_ms: int | None = None) -> None:
        """Start a new turn. `no_speech_timeout_ms` overrides the timeout for this turn
        (e.g. a longer window when waiting for a follow-up)."""
        self._timeout = (
            self._default_timeout
            if no_speech_timeout_ms is None
            else self._frames_of(no_speech_timeout_ms)
        )
        self._frames = 0
        self._speech_run = 0
        self._silence_run = 0
        self._in_speech = False
        self._last_speech_ns: int | None = None
        self._hold_left: int | None = None
        self.last_complete_prob = None
        self.end_reason = ""

    def hold(self, ms: int) -> None:
        """Re-open a turn that just ended: end it again if the user stays quiet for `ms`."""
        self._in_speech = True
        self._silence_run = 0
        self._speech_run = 0
        self._hold_left = self._frames_of(ms)

    @property
    def in_speech(self) -> bool:
        return self._in_speech

    def update(self, prob: float, frame_ns: int) -> EndpointEvent | None:
        self._frames += 1
        is_speech = prob >= self._threshold

        if is_speech:
            self._speech_run += 1
            # Short gaps between words end the moment speech resumes. Only inside a real
            # pause does speech need `resume_ms` to count, so one blip doesn't restart it.
            in_pause = self._silence_run >= self._pause
            if not self._in_speech or not in_pause or self._speech_run >= self._resume:
                self._silence_run = 0
                self._last_speech_ns = frame_ns
            else:
                self._silence_run += 1  # a blip inside a pause: keep counting the pause
        else:
            self._speech_run = 0
            self._silence_run += 1

        if not self._in_speech:
            if self._speech_run >= self._min_speech:
                self._in_speech = True
                return EndpointEvent(EndpointKind.SPEECH_STARTED)
            if self._frames >= self._timeout:
                return EndpointEvent(EndpointKind.NO_SPEECH)
            return None

        if self._frames >= self._max:
            self.end_reason = "max_length"
            return EndpointEvent(
                EndpointKind.TURN_ENDED, last_speech_ns=self._last_speech_ns, truncated=True
            )
        if self._pause_ends_turn():
            return EndpointEvent(EndpointKind.TURN_ENDED, last_speech_ns=self._last_speech_ns)
        return None

    def _pause_ends_turn(self) -> bool:
        run = self._silence_run
        if run == 0:
            self._hold_left = None if self._speech_run else self._hold_left
            return False
        if self._hold_left is not None:  # waiting for the user to carry on
            return self._ended(run >= self._hold_left, "hold_timeout")
        if self._turn_complete is None:
            return self._ended(run >= self._silence, "silence")
        if run >= self._max_silence:
            return self._ended(True, "max_silence")
        if run >= self._pause and (run - self._pause) % self._recheck == 0:
            self.last_complete_prob = self._turn_complete()
            return self._ended(self.last_complete_prob >= self._complete_threshold, "smart_turn")
        return False

    def _ended(self, ended: bool, reason: str) -> bool:
        if ended:
            self.end_reason = reason
        return ended
