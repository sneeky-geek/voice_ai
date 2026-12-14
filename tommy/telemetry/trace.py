"""Per-turn latency tracing.

A "turn" is one request: from the moment you stop talking to the moment Tommy
acts or starts speaking. Each pipeline stage calls ``trace.mark(Stage.X)`` when it
reaches its milestone. Durations between milestones are checked against
``SpanBudget``s so slow stages show up immediately in logs and evals.

See docs/design/latency-and-tracing.md.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Stage(StrEnum):
    """Milestones in one turn, in the order they normally happen."""

    WAKE_DETECTED = "wake_detected"  # wake word engine fired
    USER_STOPPED = "user_stopped"  # last voiced audio frame (from VAD)
    TURN_DETECTED = "turn_detected"  # end-of-turn decided: user is done talking
    STT_FINAL = "stt_final"  # final transcript available
    ROUTED = "routed"  # intent router chose fast path or LLM
    LLM_FIRST_TOKEN = "llm_first_token"  # first token streamed back from the LLM
    TTS_FIRST_AUDIO = "tts_first_audio"  # first audio chunk sent to the speaker
    ACTION_STARTED = "action_started"  # skill began executing (e.g. music starts)


class TurnPath(StrEnum):
    """Which route the turn took through the router."""

    FAST = "fast"  # deterministic router -> skill, no LLM
    LLM = "llm"  # Claude with tools
    ECHO = "echo"  # Phase 1: Tommy repeats what it heard
    UNKNOWN = "unknown"  # not routed yet


class SpanBudget(BaseModel):
    """Maximum allowed time between two milestones."""

    model_config = ConfigDict(frozen=True)

    name: str
    start: Stage
    end: Stage
    budget_ms: float = Field(gt=0)
    # Restrict a budget to certain paths (e.g. end-to-end targets). None = all paths.
    paths: frozenset[TurnPath] | None = None


@dataclass(frozen=True)
class SpanResult:
    name: str
    duration_ms: float
    budget_ms: float

    @property
    def over_budget(self) -> bool:
        return self.duration_ms > self.budget_ms


@dataclass
class TurnTrace:
    """Timestamps (monotonic nanoseconds) for each milestone of one turn."""

    turn_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    path: TurnPath = TurnPath.UNKNOWN
    marks_ns: dict[Stage, int] = field(default_factory=dict)

    def mark(self, stage: Stage, at_ns: int | None = None) -> None:
        """Record when ``stage`` happened. Defaults to now.

        Pass ``at_ns`` when the real time is known to be earlier than the call,
        e.g. VAD knows the exact frame where speech stopped.
        """
        self.marks_ns[stage] = time.perf_counter_ns() if at_ns is None else at_ns

    def duration_ms(self, start: Stage, end: Stage) -> float | None:
        """Milliseconds from ``start`` to ``end``, or None if either is missing."""
        if start not in self.marks_ns or end not in self.marks_ns:
            return None
        return (self.marks_ns[end] - self.marks_ns[start]) / 1_000_000

    def check(self, budgets: Iterable[SpanBudget]) -> list[SpanResult]:
        """Measure every budget that applies to this turn and has both marks."""
        results: list[SpanResult] = []
        for budget in budgets:
            if budget.paths is not None and self.path not in budget.paths:
                continue
            duration = self.duration_ms(budget.start, budget.end)
            if duration is not None:
                results.append(SpanResult(budget.name, duration, budget.budget_ms))
        return results

    def to_dict(self, budgets: Iterable[SpanBudget] = ()) -> dict[str, object]:
        """JSON-friendly form for structured logs and eval reports."""
        return {
            "turn_id": self.turn_id,
            "path": self.path.value,
            "spans": {
                r.name: {
                    "ms": round(r.duration_ms, 1),
                    "budget_ms": r.budget_ms,
                    "over": r.over_budget,
                }
                for r in self.check(budgets)
            },
        }
