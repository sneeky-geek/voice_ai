# ADR 0001: Run speech-to-text and text-to-speech locally

- **Status:** Accepted
- **Date:** 2026-12-15

## Context
Tommy needs fast, accurate speech recognition and natural speech output. Cloud services
(Deepgram, Cartesia, ElevenLabs) are very fast and accurate but send audio off the
machine, cost money per use, and fail without internet. The target Mac is an M3, which
can run modern speech models on its GPU.

## Decision
Run both locally.
- **Speech-to-text:** Parakeet or Whisper running on MLX (Apple's ML framework for
  Apple Silicon). Phase 1 benchmarks both on the eval set and keeps the better one.
- **Text-to-speech:** Kokoro, a small open model with natural-sounding voices.

## Alternatives considered
- **Cloud by default, local fallback:** best latency and accuracy, but ongoing cost and
  audio leaves the Mac.
- **Apple's built-in speech APIs:** free and local, but less accurate and harder to
  stream from Python.

## Consequences
- Private and free to run; works offline.
- Uses some GPU and memory; first load of each model takes a few seconds.
- Both sit behind the `SpeechToText` / `TextToSpeech` interfaces, so a cloud provider can
  be added if local misses the latency or accuracy targets.
