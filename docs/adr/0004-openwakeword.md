# ADR 0004: openWakeWord for wake word detection

- **Status:** Accepted
- **Date:** 2026-12-15

## Context
Tommy listens continuously for "Hey Tommy". The detector must run locally, use little
CPU, rarely trigger by mistake (< 1 per 8 hours) and rarely miss (< 5%).

## Decision
Use **openWakeWord** with a custom "Hey Tommy" model trained on synthetic speech,
plus a custom verifier model trained on 20–50 recordings of the user's voice to cut
false triggers.

## Alternatives considered
- **Picovoice Porcupine:** best accuracy and instant custom keywords, but needs an
  account and an access key validated online, and free-plan terms (including custom
  model expiry) are outside our control.

## Consequences
- Fully offline, no account, nothing expires; we own the model.
- Training "Hey Tommy" takes about an hour of setup (Colab notebook).
- Higher false-trigger rate out of the box. If the Phase 1 overnight soak test misses
  the target even with the verifier, revisit this ADR; the `WakeWordDetector`
  interface makes switching to Porcupine a one-module change.
