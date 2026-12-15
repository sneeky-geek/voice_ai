# ADR 0012: Audio eval harness, loudness gate and regression gates

- **Status:** Accepted
- **Date:** 2026-12-15

## Context
Phase 3 needs to measure how well Tommy hears and acts, not only how well it reads typed
commands. The user hasn't recorded the eval set yet, and real rooms have noise and other
people talking. The first babble runs showed a real bug: Silero VAD scores background
talk as speech, so the turn never ended until the background stopped (about 3 s), and
Parakeet transcribed the background instead of the command ("My sister is victim." for
"open chrome").

## Decision
1. **Audio eval** (`evals/run_audio_evals.py`): every command is spoken, through the real
   models, frame by frame as the live loop does it: VAD, loudness gate, Smart Turn,
   Parakeet, then the brain in dry run and Kokoro for time to first audio.
   - Audio comes from the user's recordings (`evals/audio/<id>.wav`) when they exist,
     otherwise Kokoro in 6 rotating voices (American and British) and 3 speeds.
   - Conditions: clean, pink noise at 15 dB SNR, 3-talker babble at 20 dB. Babble at
     15 dB (`babble_hard`) is report-only: Parakeet itself fails there.
   - Output: per condition, per path and per skill accuracy, word error rate, misses,
     cut-offs and p50/p95 latency, checked against the PLAN §2 targets, as JSON and a
     Markdown report (`evals/reports/latest.md`). `--check` compares with
     `evals/baselines/audio.json`.
2. **Loudness gate** (`tommy/vad/level_gate.py`), in both the live loop and the harness:
   - While listening, a speech frame only counts as the user if it is within 18 dB of
     the loudest speech frame so far in the turn. Background talk is quieter, so the
     turn ends when the user stops.
   - When the turn ends, every frame is judged against the turn's final loudest level
     and the clip sent to speech-to-text is trimmed to the user's speech plus a small
     margin (160 ms before, 240 ms after).
   - The endpointer needs 160 ms of speech to restart a pause, so a single stray frame
     (a cough, one louder word from a TV) doesn't.
3. **CI gate**: the 85 text commands through the fast-path rules, with a fixed app list,
   compared with `evals/baselines/router.json`. It fails if a command the rules got
   right is now wrong or no longer handled, or if the rules get more commands wrong.
   Free, offline, about 1 s. The audio and LLM evals need the models, so they run on
   the Mac before each commit that touches hearing or the brain.
4. **Triage loop**: `tommy --save-audio` keeps each turn's clip in `logs/turn_audio/`
   (off by default, never committed). `evals/triage.py add <turn> ...` turns a real
   mistake into case `real-NNN` with its audio, so the audio eval replays the user's
   real voice from then on.

## Alternatives considered
- **Speaker verification** (is this the enrolled user's voice?): the right long-term
  answer for TVs and other people, but needs enrollment and another model. The loudness
  gate is free and covers the common case of a near user and far background.
- **Noise suppression before VAD** (RNNoise, DeepFilterNet): removes steady noise well
  but keeps other voices, which is the failure here.
- **Running the audio eval in CI**: GitHub's macOS runners would need about 4 GB of
  models downloaded per run and have no Ollama; too slow and flaky for a per-push gate.

## Consequences
- Synthetic voices always sound finished and don't mispronounce like people do, so
  numbers on the user's recordings will be worse; the harness uses recordings
  automatically once they exist.
- A user speaking much more quietly than a nearby TV would be gated out. Range is a
  setting (`vad_level_gate_db`; `None` turns it off).
- Results are in TRACKER.md and `evals/reports/latest.md`.
