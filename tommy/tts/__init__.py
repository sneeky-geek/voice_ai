"""Text-to-speech interface (ADR 0001: local Kokoro)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from tommy.audio import AudioFrame


class TextToSpeech(Protocol):
    sample_rate: int

    def synthesize(self, text: AsyncIterator[str]) -> AsyncIterator[AudioFrame]:
        """Stream text chunks in (e.g. LLM tokens), stream audio out.

        Audio for the first sentence is emitted as soon as that sentence is
        complete, not after all the text has arrived.
        """
        ...

    def warm_up(self) -> None: ...
