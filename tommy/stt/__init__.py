"""Speech-to-text interface. Implementation: local Parakeet or Whisper on MLX (ADR 0001)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol

from tommy.audio import AudioFrame


@dataclass(frozen=True)
class Transcript:
    text: str
    is_final: bool  # False = partial result that may still change
    confidence: float | None = None


class SpeechToText(Protocol):
    def transcribe(self, audio: AsyncIterator[AudioFrame]) -> AsyncIterator[Transcript]:
        """Stream audio in, stream partial and final transcripts out."""
        ...
