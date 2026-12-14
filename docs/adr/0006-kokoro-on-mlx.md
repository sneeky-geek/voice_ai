# ADR 0006: Run Kokoro text-to-speech on MLX, not ONNX

- **Status:** Accepted
- **Date:** 2026-12-15

## Context
ADR 0001 chose Kokoro for local text-to-speech. The first implementation used
`kokoro-onnx` (ONNX Runtime). Measured on the M3, one short sentence took about
550 ms on CPU, far over the 150–200 ms budget for time to first audio. The CoreML
execution provider did not help (~460–585 ms) because most of the graph falls back
to CPU.

## Decision
Run Kokoro through **mlx-audio** on the GPU with MLX, using
`mlx-community/Kokoro-82M-bf16`.

| Sentence | ONNX (CPU) | MLX (GPU) |
|---|---|---|
| "Okay." | 293 ms | 114 ms |
| "You said: open chrome." | 549 ms | 157 ms |
| "Playing Blinding Lights by The Weeknd." | 570 ms | 235–268 ms |

## Alternatives considered
- **kokoro-onnx on CPU / CoreML:** simplest install, 2–3x slower.
- **Cloud TTS:** fastest, but against ADR 0001.

## Consequences
- About 3x faster; MLX is already used by speech-to-text, so one ML runtime.
- More dependencies: mlx-audio, misaki (text → phonemes), spaCy's small English model
  (pinned in `pyproject.toml` so nothing installs itself at runtime), transformers.
- First launch after install takes ~30 s while macOS caches libraries; after that,
  warm-up is ~3 s at startup, before Tommy says it's ready.
- Long sentences are still ~250 ms. Next lever if needed: split the first sentence at
  a comma so audio starts sooner.
