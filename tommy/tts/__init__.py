"""Text-to-speech interface. Implementation: local Kokoro (ADR 0001)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from tommy.audio import AudioFrame


class TextToSpeech(Protocol):
    sample_rate: int

    def synthesize(self, text: AsyncIterator[str]) -> AsyncIterator[AudioFrame]:
        """Stream text chunks in (e.g. LLM tokens), stream audio out.

        Implementations should start emitting audio as soon as the first sentence
        is complete, not after all the text has arrived.
        """
        ...
