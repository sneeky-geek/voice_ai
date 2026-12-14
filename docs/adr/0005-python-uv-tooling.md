# ADR 0005: Python 3.12 with uv, ruff, mypy and pytest

- **Status:** Accepted
- **Date:** 2026-12-15

## Context
Tommy combines audio, ML models, async streaming and macOS automation. We need a
language with strong libraries for all of these, and tooling that catches mistakes early.

## Decision
- **Python 3.12** with `asyncio`. 3.12 rather than 3.13 because ML and audio libraries
  (MLX, onnxruntime, openWakeWord) support it most reliably.
- **uv** for Python versions, virtual environments, dependencies and the lockfile.
- **ruff** for linting and formatting, **mypy --strict** for types, **pytest** for tests.
- **pre-commit** runs these locally before each commit; **GitHub Actions** runs them on
  every push and PR (on macOS, since Tommy is macOS-only).
- A Swift menu bar shell may be added in Phase 6.

## Alternatives considered
- **Swift-only:** best macOS integration, but weak ML and audio-model ecosystem.
- **poetry / pip + venv:** slower and more moving parts than uv.

## Consequences
- One command (`uv sync`) sets up everything, reproducibly via `uv.lock`.
- macOS CI runners use more GitHub Actions minutes than Linux ones; acceptable for a
  macOS-only app.
