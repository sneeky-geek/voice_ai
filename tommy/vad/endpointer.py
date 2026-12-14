"""End-of-turn detection: decides when the user has started and finished talking.

Feed it one VAD probability per frame. It reports:
- SPEECH_STARTED once enough consecutive speech frames are seen,
- TURN_ENDED after speech followed by enough silence,
- NO_SPEECH if nothing is said before the timeout,
- TURN_ENDED (truncated) if the utterance hits the max length.

Pure logic with no audio or models, so it is fully unit-tested.
"""

from __future__ import annotations

import math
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
    ) -> None:
        def frames(ms: int) -> int:
            return max(1, math.ceil(ms / frame_ms))

        self._threshold = threshold
        self._min_speech = frames(min_speech_ms)
        self._silence = frames(silence_ms)
        self._timeout = frames(no_speech_timeout_ms)
        self._max = frames(max_utterance_ms)
        self.reset()

    def reset(self) -> None:
        self._frames = 0
        self._speech_run = 0
        self._silence_run = 0
        self._in_speech = False
        self._last_speech_ns: int | None = None

    @property
    def in_speech(self) -> bool:
        return self._in_speech

    def update(self, prob: float, frame_ns: int) -> EndpointEvent | None:
        self._frames += 1
        is_speech = prob >= self._threshold

        if is_speech:
            self._speech_run += 1
            self._silence_run = 0
            self._last_speech_ns = frame_ns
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

        if self._silence_run >= self._silence:
            return EndpointEvent(EndpointKind.TURN_ENDED, last_speech_ns=self._last_speech_ns)
        if self._frames >= self._max:
            return EndpointEvent(
                EndpointKind.TURN_ENDED, last_speech_ns=self._last_speech_ns, truncated=True
            )
        return None
