"""Voice activity detection: is someone speaking in this frame?"""

from __future__ import annotations

from typing import Protocol

from tommy.audio import AudioFrame


class VoiceActivityDetector(Protocol):
    def speech_prob(self, frame: AudioFrame) -> float:
        """Probability (0..1) that the frame contains speech."""
        ...

    def reset(self) -> None: ...
