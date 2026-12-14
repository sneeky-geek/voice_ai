"""Wake word detection interface. Implementation: openWakeWord (ADR 0004), Phase 1."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from tommy.audio import AudioFrame


@dataclass(frozen=True)
class WakeEvent:
    keyword: str
    score: float  # model confidence, 0..1
    timestamp_ns: int  # perf_counter_ns when the frame was processed


class WakeWordDetector(Protocol):
    """Consumes fixed-size frames; returns an event when the wake word is heard."""

    def process(self, frame: AudioFrame) -> WakeEvent | None: ...

    def reset(self) -> None:
        """Clear internal state, e.g. after a detection, to avoid double-triggering."""
        ...
