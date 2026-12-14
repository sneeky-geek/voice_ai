"""Writes one JSON line per turn to logs/turns.jsonl and a readable summary to the console."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING

from tommy.telemetry.trace import SpanBudget

if TYPE_CHECKING:
    from tommy.pipeline import TurnRecord

log = logging.getLogger("tommy.turns")


class TurnLogger:
    def __init__(self, path: Path, budgets: Iterable[SpanBudget]) -> None:
        self._path = path
        self._budgets = tuple(budgets)
        path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, record: TurnRecord) -> None:
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            **record.trace.to_dict(self._budgets),
            "transcript": record.transcript,
            "response": record.response,
            "interrupted": record.interrupted,
            "outcome": record.outcome,
        }
        with self._path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

        results = record.trace.check(self._budgets)
        timings = "  ".join(
            f"{r.name}={r.duration_ms:.0f}ms{'!' if r.over_budget else ''}" for r in results
        )
        flags = " (interrupted)" if record.interrupted else ""
        log.info("turn %s [%s]%s  %s", record.trace.turn_id, record.outcome, flags, timings)
