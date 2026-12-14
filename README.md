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
uv sync                      # create .venv and install everything (Python 3.12 is fetched automatically)
uv run pre-commit install    # run lint, format and type checks before every commit
uv run tommy                 # run the app
```

## Everyday commands

```bash
uv run pytest                # tests
uv run ruff check .          # lint
uv run ruff format .         # format
uv run mypy                  # type check
uv run python evals/record.py  # record your voice for the eval set
```

## Repository layout

```
tommy/            the app
  audio/          audio frame types (capture/playback in Phase 1)
  wakeword/       wake word interface (openWakeWord)
  stt/            speech-to-text interface (local, MLX)
  tts/            text-to-speech interface (local, Kokoro)
  telemetry/      per-turn latency tracing
  eval/           eval case schema and loader
  intents.py      intents Tommy understands + permission tiers
  config.py       settings and latency budgets
evals/            eval set (cases.yaml) and recording script
tests/            unit tests
docs/             design docs and ADRs
```
