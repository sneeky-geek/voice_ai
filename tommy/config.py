"""Runtime settings and the latency budget (PLAN.md section 2)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from tommy.telemetry.trace import SpanBudget, Stage, TurnPath

DEFAULT_BUDGETS: tuple[SpanBudget, ...] = (
    # Per-stage budgets (p50 targets).
    SpanBudget(
        name="end_of_turn",
        start=Stage.USER_STOPPED,
        end=Stage.TURN_DETECTED,
        budget_ms=300,
    ),
    SpanBudget(name="stt", start=Stage.TURN_DETECTED, end=Stage.STT_FINAL, budget_ms=150),
    SpanBudget(name="router", start=Stage.STT_FINAL, end=Stage.ROUTED, budget_ms=10),
    SpanBudget(
        name="llm_ttft",
        start=Stage.ROUTED,
        end=Stage.LLM_FIRST_TOKEN,
        budget_ms=500,
        paths=frozenset({TurnPath.LLM}),
    ),
    SpanBudget(
        name="tts_first_audio",
        start=Stage.LLM_FIRST_TOKEN,
        end=Stage.TTS_FIRST_AUDIO,
        budget_ms=150,
        paths=frozenset({TurnPath.LLM}),
    ),
    # End-to-end targets (p95 SLOs).
    SpanBudget(
        name="e2e_fast",
        start=Stage.USER_STOPPED,
        end=Stage.ACTION_STARTED,
        budget_ms=500,
        paths=frozenset({TurnPath.FAST}),
    ),
    SpanBudget(
        name="e2e_llm",
        start=Stage.USER_STOPPED,
        end=Stage.TTS_FIRST_AUDIO,
        budget_ms=1200,
        paths=frozenset({TurnPath.LLM}),
    ),
)


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    # Audio: 16 kHz mono int16 is what openWakeWord, Silero VAD and the STT models expect.
    sample_rate: int = 16_000
    # openWakeWord processes 80 ms frames (1280 samples at 16 kHz).
    frame_ms: int = 80

    wake_word: str = "hey_tommy"
    # Score above which a frame counts as the wake word. Tuned in Phase 1 soak tests.
    wake_threshold: float = Field(default=0.5, ge=0.0, le=1.0)

    budgets: tuple[SpanBudget, ...] = DEFAULT_BUDGETS

    @property
    def frame_samples(self) -> int:
        return self.sample_rate * self.frame_ms // 1000
