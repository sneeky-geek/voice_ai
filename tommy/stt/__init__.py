"""Speech-to-text interface (ADR 0001: local models on MLX).

The local models transcribe a whole utterance at once rather than streaming
partial results. On an M3 this is fast enough for short commands; the pipeline
calls ``transcribe`` in a worker thread so the event loop keeps reading the mic.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from tommy.audio import AudioFrame


@dataclass(frozen=True)
class Transcript:
    text: str
    is_final: bool = True
    confidence: float | None = None


class SpeechToText(Protocol):
    name: str

    def transcribe(self, audio: AudioFrame) -> Transcript:
        """Transcribe one utterance of 16 kHz mono int16 audio."""
        ...

    def warm_up(self) -> None:
        """Load weights and compile GPU kernels so the first real turn is fast."""
        ...
