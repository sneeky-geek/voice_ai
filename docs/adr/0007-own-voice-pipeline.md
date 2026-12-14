# ADR 0007: Own asyncio voice pipeline instead of Pipecat

- **Status:** Accepted
- **Date:** 2026-12-15

## Context
PLAN.md proposed Pipecat, an open-source framework for voice agents, to avoid
building streaming, turn-taking and interruptions ourselves. With everything running
locally (ADR 0001), Tommy needs:
- a wake word gate before anything else runs,
- local MLX models that transcribe whole utterances rather than stream,
- per-stage timing on every turn (latency is the top requirement).

## Decision
Write a small state machine on `asyncio` (`tommy/pipeline.py`, ~250 lines):
IDLE → LISTENING → THINKING → SPEAKING, with barge-in back to LISTENING.
Heavy model calls run in worker threads; the mic loop never blocks.

## Alternatives considered
- **Pipecat:** mature and feature-rich, but built around cloud services and
  frame-processor graphs. Adding a wake word gate and exact per-stage timing would
  mean working around it, and it adds a large dependency to understand.
- **LiveKit Agents:** built for WebRTC rooms; overkill for one local user.

## Consequences
- Every stage is visible and traced; the state machine is fully unit-tested with
  fake models (`tests/test_pipeline.py`).
- We own barge-in, echo handling and turn-taking. If that grows complex, revisit.
