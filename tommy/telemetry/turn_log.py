"""Writes one JSON line per turn to logs/turns.jsonl and a readable summary to the console."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING

import soundfile as sf

from tommy.telemetry.trace import SpanBudget

if TYPE_CHECKING:
    from tommy.pipeline import TurnRecord

log = logging.getLogger("tommy.turns")


class TurnLogger:
    def __init__(
        self,
        path: Path,
        budgets: Iterable[SpanBudget],
        *,
        audio_dir: Path | None = None,
        sample_rate: int = 16_000,
    ) -> None:
        self._path = path
        self._budgets = tuple(budgets)
        self._audio_dir = audio_dir  # None: don't keep turn audio
        self._rate = sample_rate
        path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, record: TurnRecord) -> None:
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            **record.trace.to_dict(self._budgets),
            "transcript": record.transcript,
            "response": record.response,
            "interrupted": record.interrupted,
            "outcome": record.outcome,
            "followup": record.followup,
        }
        if self._audio_dir is not None and record.audio is not None and len(record.audio):
            self._audio_dir.mkdir(parents=True, exist_ok=True)
            wav = self._audio_dir / f"{record.trace.turn_id}.wav"
            sf.write(wav, record.audio, self._rate, subtype="PCM_16")
            entry["audio"] = str(wav)
        with self._path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

        results = record.trace.check(self._budgets)
        timings = "  ".join(
            f"{r.name}={r.duration_ms:.0f}ms{'!' if r.over_budget else ''}" for r in results
        )
        flags = " (interrupted)" if record.interrupted else ""
        log.info("turn %s [%s]%s  %s", record.trace.turn_id, record.outcome, flags, timings)
