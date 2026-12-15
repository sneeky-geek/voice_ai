"""Loudness gate: only sound near the user's own loudness counts as the user speaking.

Silero VAD answers "is this speech?", not "is this the user?". Quiet background talk
(a TV, people across the room) scores as speech, so Tommy never hears the user pause
and keeps recording until the background stops; speech-to-text then transcribes the
background instead of the command.

The user is close to the mic and much louder than background talk. So within a turn,
a frame only counts as speech if it is also within `range_db` of the loudest speech
frame so far. Measured on synthetic commands: 90% of a command's frames are within
19 dB of its loudest frame; background talk 20 dB below the user stays under -18 dB.
"""

from __future__ import annotations

import math

import numpy as np

from tommy.audio import AudioFrame


def frame_db(frame: AudioFrame) -> float:
    x = frame.astype(np.float64) / 32768.0
    return 20 * math.log10(math.sqrt(float(np.mean(x * x))) + 1e-9)


class LevelGate:
    def __init__(self, range_db: float | None = 18.0, threshold: float = 0.5) -> None:
        self._range = range_db
        self._threshold = threshold
        self.reset()

    def reset(self) -> None:
        self.loudest_db = -math.inf

    def gate(self, frame: AudioFrame, prob: float, level: float | None = None) -> float:
        """The VAD probability, or 0 if the frame is too quiet to be the user."""
        if self._range is None or prob < self._threshold:
            return prob
        level = frame_db(frame) if level is None else level
        self.loudest_db = max(self.loudest_db, level)
        return prob if level >= self.loudest_db - self._range else 0.0


def speech_span(
    levels_db: list[float],
    probs: list[float],
    *,
    range_db: float | None,
    threshold: float = 0.5,
    before: int = 2,
    after: int = 3,
) -> tuple[int, int]:
    """Frame range [start, end) to transcribe: the user's speech plus a small margin.

    Judged after the turn, against the loudest frame of the whole turn, so background
    talk before the user started (when there was no reference level yet) is dropped.
    Speech-to-text models get distracted by background voices in the lead-in and tail.
    """
    if not levels_db:
        return 0, 0
    loud = max((lv for lv, p in zip(levels_db, probs, strict=True) if p >= threshold),
               default=max(levels_db))  # fmt: skip
    floor = -math.inf if range_db is None else loud - range_db
    voiced = [i for i, (lv, p) in enumerate(zip(levels_db, probs, strict=True))
              if p >= threshold and lv >= floor]  # fmt: skip
    if not voiced:
        return 0, len(levels_db)
    return max(0, voiced[0] - before), min(len(levels_db), voiced[-1] + 1 + after)
