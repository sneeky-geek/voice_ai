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
uv run tommy                       # wake word -> speak -> Tommy does it
uv run tommy --barge-in speech     # interrupt by just talking (wear headphones)
uv run tommy --voice bm_george     # different voice (am_michael, am_adam, af_heart, ...)
uv run tommy --silence-ms 320      # end your turn sooner (may cut you off mid-pause)
uv run tommy --say "Hello"         # speak a sentence and exit
uv run tommy --list-devices        # microphones and speakers
```

Each turn's latency breakdown is printed and appended to `logs/turns.jsonl`.

### Typing instead of talking

```bash
uv run tommy --text              # type commands, Tommy prints its replies (actions are real)
uv run tommy --text --dry-run    # shows what Tommy would do, without doing it
uv run tommy --echo              # Phase 1 behaviour: repeat what it heard
uv run tommy --local-model gemma4:e4b                 # try another Ollama model
uv run tommy --llm claude --model claude-haiku-5-5   # use Claude instead
```

### The language model (free, local)

Simple commands ("open chrome", "pause", "volume 30") are handled by rules. Everything
else goes to a small model running on your Mac through [Ollama](https://ollama.com):

```bash
ollama pull qwen3.5:4b   # once, ~4 GB
```

Keep the Ollama app running. To use Claude instead (more accurate, billed per command):

```bash
brew install anthropics/tap/ant
ant auth login        # or set ANTHROPIC_API_KEY
uv run tommy --llm claude
```

### Spotify

For exact Spotify matches ("play blinding lights" plays that song), create an app at
developer.spotify.com and store its credentials in the macOS Keychain:

```bash
security add-generic-password -U -s tommy -a spotify_client_id -w
security add-generic-password -U -s tommy -a spotify_client_secret -w
```

(`-w` with no value prompts for it, so it doesn't end up in your shell history.)
Without them, Tommy opens Spotify's search for what you asked.

## Everyday commands

```bash
uv run pytest                # tests
uv run ruff check .          # lint
uv run ruff format .         # format
uv run mypy                  # type check
uv run python evals/record.py        # record your voice for the eval set
uv run python evals/bench_stt.py     # speech-to-text accuracy + latency, Parakeet vs Whisper
uv run python evals/e2e_synthetic.py # whole voice loop on real models, no mic
uv run python evals/run_evals.py --no-llm  # command understanding, router only (free)
uv run python evals/run_evals.py           # command understanding with the local model (free)
uv run python evals/run_evals.py --llm claude  # same, with Claude (billed)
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
  brain/          fast path + Claude with tools
  router/         fast-path rules for common commands
  skills/         actions: apps, volume, timers, Spotify, YouTube, web
  telemetry/      per-turn latency tracing
  eval/           eval case schema and loader
  intents.py      intents Tommy understands + permission tiers
  config.py       settings and latency budgets
evals/            eval set (cases.yaml) and recording script
tests/            unit tests
docs/             design docs and ADRs
```
