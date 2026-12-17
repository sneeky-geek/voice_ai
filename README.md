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
uv run tommy --turn silence        # fixed-silence turn ending instead of Smart Turn
uv run tommy --silence-ms 600      # with --turn silence: wait longer before answering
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

Keep the Ollama app running.

There is also a smaller, faster model trained for Tommy (2.3 GB of memory, replies in about
0.3 s, weaker on facts). Build it with [training/README.md](training/README.md), then run:

```bash
uv run tommy --llm tuned
```

To use Claude instead (more accurate, billed per command):

```bash
brew install anthropics/tap/ant
ant auth login        # or set ANTHROPIC_API_KEY
uv run tommy --llm claude
```

### Notes, reminders and Mac timers

- "Jot down that the garage code is 4417", "what did I note about the garage?"
- "Add milk to my shopping list", "what's on my shopping list?"
- "Take notes", then any number of sentences, then "done"
- "Remind me to call the bank tomorrow at 5" (saved in the Reminders app)

These need `qwen3.5:4b` or Claude for now: the fine-tuned model hasn't learned them yet.
Notes are kept in `~/Library/Application Support/Tommy/notes.db`.

**Setup.** The first reminder makes macOS ask whether Tommy may control Reminders: allow it.
For timers in the Clock app, add the shortcut once:

```bash
open "shortcuts/Tommy Timer.shortcut"   # then click Add Shortcut
```

Adding it loses the timer's length, so set that by hand: double-click Tommy Timer in the
Shortcuts app, right-click the length in the last step, choose **Select Variable** and click
**Numbers**. Then change the unit to **seconds**. It must read "Start timer for Numbers
seconds"; with minutes, a 5-minute timer would run for 5 hours.

Without it, timers still work but run inside Tommy and are lost when it quits.

### Spotify

To play songs, playlists and your Liked Songs, Tommy controls Spotify through the
Spotify Web API, signed in as you. This needs **Spotify Premium** (Spotify's rule since
February 2026). One-time setup, about 5 minutes:

1. Go to developer.spotify.com/dashboard, log in, and click **Create app**.
   - Name: `Tommy`, any description.
   - Redirect URI: `http://127.0.0.1:8765/callback` (click **Add**).
   - Tick **Web API**, accept the terms, **Save**.
2. Open the app's **Settings** and copy the **Client ID** (no secret needed).
3. Save it in your Keychain (it asks for the value, so it stays out of shell history):
   ```bash
   security add-generic-password -U -s tommy -a spotify_client_id -w
   ```
4. Sign in once; your browser opens to approve Tommy:
   ```bash
   uv run tommy --spotify-login
   ```

If Spotify says your account isn't registered for the app, add your Spotify email under
the app's **User Management** and sign in again. Not connected: Tommy opens Spotify's
search page and tells you to connect.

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
uv run python evals/run_evals.py --check   # CI gate: router vs evals/baselines/router.json
uv run python evals/run_audio_evals.py     # spoken commands x clean/noise/babble, full report
uv run python evals/run_audio_evals.py --check  # fail if worse than evals/baselines/audio.json
uv run python evals/run_audio_evals.py --limit 10 --conditions clean --no-llm  # quick check
uv run tommy --save-audio                  # keep each turn's audio (logs/turn_audio/)
uv run python evals/run_conversations.py   # test whole conversations (free, about 3 minutes)
uv run tommy --orb-demo                    # preview the on-screen orb (no microphone)
uv run tommy --no-orb                      # run without the orb
uv run tommy --no-conversation             # wake word before every command
uv run tommy --followup-s 12               # wait longer for a follow-up (default 8 s)
uv run python scripts/voice_samples.py     # hear the voice options, then: --voice "<name>"
uv run python evals/triage.py list         # turns with audio; `add` makes one an eval case
```

## Repository layout

How it all fits together: [ARCHITECTURE.md](ARCHITECTURE.md).

```
tommy/            the app
  pipeline.py     the voice loop state machine
  audio/          mic capture, speaker playback
  wakeword/       wake word (openWakeWord)
  vad/            voice activity (Silero) + end-of-turn detection (Smart Turn)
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
shortcuts/        the shortcut that starts timers in the Clock app
training/         fine-tuning Tommy's own small model
tests/            unit tests
docs/             design docs and ADRs
```
