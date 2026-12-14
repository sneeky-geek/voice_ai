# Tommy

A low-latency, local-first voice assistant for macOS. Say **"Hey Tommy"** and it plays
Spotify, opens apps, searches YouTube and the web, and helps book flights and hotels.

- **Plan:** [PLAN.md](PLAN.md): goals, targets, architecture, phases
- **Change log:** [TRACKER.md](TRACKER.md): every change, timestamped
- **Decisions:** [docs/adr/](docs/adr/)
- **Design docs:** [docs/design/](docs/design/)

## Setup

Requires macOS on Apple Silicon and [uv](https://docs.astral.sh/uv/) (`brew install uv`).

```bash
uv sync                                   # install everything (Python 3.12 fetched automatically)
uv run python scripts/download_models.py  # wake word, VAD, STT and TTS models (~3 GB, once)
uv run pre-commit install                 # lint, format and type checks before every commit
uv run tommy                              # start Tommy, then say "Hey Jarvis" (stand-in wake word)
```

macOS will ask to allow microphone access for your terminal the first time.

## Running Tommy

```bash
uv run tommy                       # wake word -> speak -> Tommy repeats what it heard (Phase 1)
uv run tommy --barge-in speech     # interrupt by just talking (wear headphones)
uv run tommy --voice bm_george     # different voice (am_michael, am_adam, af_heart, ...)
uv run tommy --silence-ms 320      # end your turn sooner (may cut you off mid-pause)
uv run tommy --say "Hello"         # speak a sentence and exit
uv run tommy --list-devices        # microphones and speakers
```

Each turn's latency breakdown is printed and appended to `logs/turns.jsonl`.

## Everyday commands

```bash
uv run pytest                # tests
uv run ruff check .          # lint
uv run ruff format .         # format
uv run mypy                  # type check
uv run python evals/record.py        # record your voice for the eval set
uv run python evals/bench_stt.py     # speech-to-text accuracy + latency, Parakeet vs Whisper
uv run python evals/e2e_synthetic.py # whole voice loop on real models, no mic
```

## Repository layout

```
tommy/            the app
  pipeline.py     the voice loop state machine
  audio/          mic capture, speaker playback
  wakeword/       wake word (openWakeWord)
  vad/            voice activity (Silero) + end-of-turn detection
  stt/            speech-to-text (Parakeet / Whisper on MLX)
  tts/            text-to-speech (Kokoro on MLX)
  mlx_thread.py   keeps all GPU (MLX) work on one thread
  telemetry/      per-turn latency tracing
  eval/           eval case schema and loader
  intents.py      intents Tommy understands + permission tiers
  config.py       settings and latency budgets
evals/            eval set (cases.yaml) and recording script
tests/            unit tests
docs/             design docs and ADRs
```
