# Project Tommy — Change Tracker

Timestamped log of every change implemented. Newest entries at the top.
For the overall plan and phase checklist, see [PLAN.md](PLAN.md).

## How to log a change

Add a new entry at the top of the **Log** section using this template:

```markdown
### YYYY-MM-DD HH:MM TZ — <short title>
- **Phase:** <0–6>
- **Type:** feat | fix | perf | refactor | docs | test | chore | decision
- **Summary:** <what changed and why, 1–3 lines>
- **How it works:** <brief explanation of the implementation: the flow, the key pieces, and how they connect>
- **Tech used:** <libraries, APIs, models, tools, and why each was chosen>
- **Files:** <main files or folders touched>
- **Metrics:** <latency / accuracy numbers before → after, if relevant; otherwise "n/a">
- **Commit / PR:** <hash or link>
- **Follow-ups:** <anything left to do, or "none">
```

Rules:
- One entry per merged change (or per logical group of small commits).
- Get the timestamp with `date "+%Y-%m-%d %H:%M %Z"`.
- Decisions get type `decision` and should also update the relevant table in PLAN.md.
- Never edit old entries except to fix typos; add a new entry to correct or revert something.

## Status at a glance

| Phase | Name | Status | Started | Completed |
|---|---|---|---|---|
| 0 | Foundations | In progress | 2026-12-15 | — |
| 1 | Voice loop MVP | In progress | 2026-12-15 | — |
| 2 | Brain and core skills | In progress | 2026-12-15 | — |
| 3 | Quality and evals | Not started | — | — |
| 4 | Agentic tasks and booking | Not started | — | — |
| 5 | Memory and personalization | Not started | — | — |
| 6 | Productization | Not started | — | — |

---

## Log

### 2026-12-15 03:50 IST — Fix: Tommy cut users off mid-sentence and ignored earlier requests
- **Phase:** 2 (also closes a Phase 1 follow-up: end of turn under 300 ms)
- **Type:** fix
- **Summary:** Real-use logs showed "Play…" heard as "Played" (cut off at a short pause) and "Play the song" sent to Spotify as a search for "the song" (no context). Tommy now decides when you've finished like a person does, and anything referring back to earlier conversation goes to the language model, which has the history.
- **How it works:** *Turn-taking:* at the first 240 ms pause, Smart Turn v3 judges from your voice whether you're done. Done: the turn ends. Not done: keep listening, re-ask every 400 ms, end after 2 s of silence regardless. After transcribing, if the words end on "from", "the", "and", "um", a bare "play"…, Tommy listens up to 1.5 s more (max twice) and joins the rest; audio during transcription is kept, and if you stay quiet it reuses the transcript instead of re-running speech-to-text. *Context:* the fast-path rules now skip commands with back-references ("it", "that", "again", "the song", "the first one"…) unless they're fixed phrases like "turn it up" or "skip it"; those go to the LLM with the conversation history, which now lasts 5 minutes instead of 3. Also: "Blinding Lights by The Weeknd" + artist "The Weeknd" is tidied before searching Spotify.
- **Tech used:** Smart Turn v3.2 (Pipecat, BSD-2; Whisper Tiny encoder + classifier, 8 MB int8 ONNX) on ONNX Runtime CPU (~14 ms); Whisper feature extractor from `transformers` (already installed); regex word check.
- **Files:** `tommy/vad/smart_turn.py`, `tommy/vad/turn_text.py`, `tommy/vad/endpointer.py`, `tommy/pipeline.py`, `tommy/config.py`, `tommy/app.py` (`--turn`), `tommy/models.py`, `scripts/download_models.py`, `tommy/router/rules.py`, `tommy/skills/media.py`, `evals/e2e_synthetic.py` (`--turn`), tests, `docs/adr/0011-smart-turn-taking.md`, PLAN.md, README.md
- **Metrics:** synthetic end-to-end (20 commands, real models): end of turn p50 417 → **281 ms** (budget 300 ✓), p95 418 → 368 ms; e2e p50 752 → **583 ms**, p95 840 → 765 ms; transcripts unchanged. Router eval still 59/85 fast, 0 wrong. Tests 197 → 223.
- **Commit / PR:** 1497e6c (pushed to main)
- **Follow-ups:** confirm on the user's real voice (pauses, "um"s); tune `turn_hold_ms` / threshold from logs.

### 2026-12-15 03:22 IST — Fix: Spotify opened but never started playback
- **Phase:** 2
- **Type:** fix
- **Summary:** Tommy could open Spotify, its search page and Liked Songs, but nothing played. Tommy now signs in to the user's Spotify (Premium) through the Web API and starts songs, albums, playlists, artists and Liked Songs on the Mac's Spotify app.
- **How it works:** Tested on the Mac: AppleScript plays a song only when given its ID, and Spotify ignores Liked Songs from AppleScript entirely. Now `uv run tommy --spotify-login` runs the OAuth PKCE flow once (browser approval, one-shot callback server on 127.0.0.1:8765, refresh token saved in the Keychain). "Play X" searches the Web API (track + artist filters when an artist is named) and calls "start playback" on this Mac's Spotify device: a song by ID, or an album/playlist/artist as a context so it continues. Liked Songs plays the user's collection, falling back to the 50 newest liked songs. If Spotify isn't running it's launched and Tommy waits for it to come online. Errors are spoken plainly (not signed in, no Premium, Spotify not ready). "Play my favourite songs" / "saved tracks" / "library" now count as Liked Songs.
- **Tech used:** Spotify Web API (search, devices, start playback, shuffle, saved tracks); OAuth 2.0 authorization code with PKCE (no client secret); `keyring` (writes the Keychain through the Security framework rather than a command line other processes could read); Python's http.server for the one-shot redirect; AppleScript kept for pause/next.
- **Files:** `tommy/skills/spotify.py` (new), `tommy/skills/media.py`, `tommy/secrets.py`, `tommy/app.py` (`--spotify-login`), `tommy/router/rules.py`, `tests/test_spotify.py`, `tests/test_router.py`, `docs/adr/0010-spotify-web-api-playback.md`, README.md, PLAN.md
- **Metrics:** tests 185 → 197. Real playback not yet verified on the user's account (needs their sign-in).
- **Commit / PR:** 1497e6c (pushed to main)
- **Follow-ups:** user creates the Spotify app and runs `--spotify-login`; verify songs, a playlist and Liked Songs play.

### 2026-12-15 03:00 IST — Phase 2: local LLM (Qwen3.5 4B via Ollama) as the default brain
- **Phase:** 2
- **Type:** feat + decision (D5, ADR 0009)
- **Summary:** Commands the fast path can't handle now go to a free model running on the Mac instead of the Claude API. Compared Gemma 4 E4B and Qwen3.5 4B on the eval set; chose Qwen (more accurate, half the memory). Claude stays available with `--llm claude`.
- **How it works:** `LocalBrain` sends the conversation, the instructions and every skill as a tool to Ollama's chat API (thinking off, temperature 0, streaming). If the model calls a skill, the arguments are validated by the skill's pydantic model, the skill runs, and Tommy speaks the skill's own confirmation, so a command costs one model call. Invalid tool calls go back to the model once to be fixed. Plain answers stream straight to speech with markdown symbols stripped. The warm-up sends the real instructions so Ollama keeps them processed (first command ~0.2 s to read the prompt instead of ~5 s). The current time is added to the end of the newest message only, because small models read a leading timestamp back. `open_app` now opens a website when given one ("linkedin.com"). Eval scoring compares search queries by meaningful words and URLs without "https://" or "www".
- **Tech used:** Ollama 0.40 (local model server, MLX runner on Apple Silicon) and its Python client; Qwen3.5 4B (nvfp4, 4.5B parameters); Gemma 4 E4B tested and rejected for memory use.
- **Files:** `tommy/brain/local.py`, `tommy/brain/__init__.py` (LanguageModel interface), `tommy/app.py` (`--llm`, `--local-model`, warm-up), `tommy/config.py`, `tommy/skills/system.py`, `tommy/eval/scoring.py`, `evals/run_evals.py`, `tests/test_local_brain.py`, `docs/adr/0009-local-llm-qwen-via-ollama.md`, PLAN.md, README.md
- **Metrics:** eval (85 cases): gemma4:e4b 72–74 correct, action p50 0.6 s / p95 2.2 s, 13 GB memory; **qwen3.5:4b 77 correct (90.6%), action p50 1.5 s / p95 2.5 s, 7.4 GB**. Fast path unchanged: 59/85, all correct. Tests 177 → 185.
- **Commit / PR:** 8babe0b (pushed to main)
- **Follow-ups:** LLM-path latency above target (~1.5 s for a tool call); free weather source; "tell me a joke" refused; clarifying replies not always phrased as questions.

### 2026-12-15 02:05 IST — Phase 2: brain, fast-path router and core skills
- **Phase:** 2
- **Type:** feat
- **Summary:** Tommy now does things instead of repeating you. Common commands run through instant rules; everything else goes to Claude Opus 5.5, which picks a skill (tool) to run or answers. Skills: open/quit apps, volume, mute, timers, Spotify, YouTube, web search, open website.
- **How it works:** transcript → `Brain.respond` → `route()` tries ordered regex rules on the normalized text. A match runs the skill directly (~1 ms) and Tommy says a short confirmation. No match → `ClaudeBrain` streams a request with every skill as a strict tool plus web search; tool calls are validated against the skill's pydantic model, run, and their results sent back until Claude replies; reply text streams straight into text-to-speech. History is append-only (cache-friendly) and resets after 3 min quiet; fast-path turns are added to it so "turn it up" follows "play coldplay". If Tommy's reply ends with "?", it listens again without the wake word. Timers announce themselves when Tommy is idle. Spotify plays via AppleScript; exact song/playlist IDs come from the Spotify Web API (client-credentials, keys in Keychain), otherwise it opens Spotify search. YouTube uses yt-dlp to find the top video and opens it in Chrome. `--text` mode lets you type commands; `--dry-run` records actions without doing them.
- **Tech used:** Anthropic Python SDK (streaming, strict tools with eager input streaming, `effort: low`, prompt caching, server-side refusal fallback, `web_search_20260318`); pydantic (tool schemas + validation); AppleScript via `osascript` (Spotify, volume, quitting apps); `open -a` (apps, Chrome URLs); Spotify Web API (search); yt-dlp (YouTube lookup); macOS Keychain via `security` (secrets). Decision record: ADR 0008.
- **Files:** `tommy/brain/`, `tommy/router/`, `tommy/skills/`, `tommy/secrets.py`, `tommy/eval/scoring.py`, `tommy/pipeline.py`, `tommy/app.py`, `tommy/config.py`, `evals/run_evals.py`, `tests/test_router.py`, `tests/test_skills.py`, `tests/test_brain.py`, `docs/adr/0008-brain-fast-path-plus-claude.md`
- **Metrics:** router-only eval (85 cases, travel skipped): 59 handled on the fast path, 59/59 correct, ~1 ms. Full eval with Claude not run yet (needs sign-in, billed). Tests 38 → 177.
- **Commit / PR:** 8babe0b (pushed to main)
- **Follow-ups:** sign in to Claude and run the full eval (exit: > 90% success); Spotify developer credentials; verify "play my liked songs"; tune the fast path from real-use logs.

### 2026-12-15 01:35 IST — Phase 1: voice loop on local models (echo mode)
- **Phase:** 1
- **Type:** feat / perf / decision
- **Summary:** Tommy now listens for a wake word, records until you stop talking, transcribes locally, and speaks back what it heard, with barge-in and per-stage latency traces. Parakeet chosen over Whisper (10x faster). TTS moved from ONNX/CPU to MLX/GPU (3x faster; ADR 0006). Own asyncio pipeline instead of Pipecat (ADR 0007). Lockfile restricted to macOS so openWakeWord 0.6 resolves.
- **How it works:** The mic delivers 80 ms frames (16 kHz) from PortAudio's audio thread into an asyncio queue. A state machine (`tommy/pipeline.py`) moves IDLE → LISTENING → THINKING → SPEAKING. In IDLE, openWakeWord scores each frame; a hit plays a beep and starts LISTENING. Silero VAD scores each frame; the endpointer ends the turn after 400 ms of silence and back-dates "user stopped" to the last voiced frame. The utterance goes to Parakeet; the reply text streams into Kokoro, split at the first clause and then by sentence so audio starts early; the speaker pulls audio from a thread-safe buffer that `stop_now()` clears instantly for barge-in. All MLX calls run on one dedicated thread, because MLX GPU streams are per-thread. Each turn writes a JSON trace to `logs/turns.jsonl`.
- **Tech used:** openWakeWord 0.6 (ONNX), Silero VAD v4 (ONNX), Parakeet TDT 0.6B v2 via parakeet-mlx, Whisper large-v3-turbo via mlx-whisper (benchmark only), Kokoro-82M via mlx-audio + misaki + spaCy, MLX (Apple GPU), sounddevice/PortAudio, asyncio, scipy (resampling for tests), pytest-asyncio.
- **Files:** `tommy/pipeline.py`, `tommy/mlx_thread.py`, `tommy/models.py`, `tommy/audio/io.py`, `tommy/vad/` (`silero.py`, `endpointer.py`), `tommy/wakeword/openwakeword_detector.py`, `tommy/stt/` (`parakeet.py`, `whisper.py`), `tommy/tts/` (`kokoro.py`, `sentences.py`), `tommy/telemetry/turn_log.py`, `tommy/eval/metrics.py`, `tommy/app.py`, `scripts/download_models.py`, `evals/bench_stt.py`, `evals/e2e_synthetic.py`, `tests/` (endpointer, sentences, pipeline, metrics), `docs/adr/0006`, `docs/adr/0007`, `docs/design/wake-word-training.md`
- **Metrics:** STT bench (100 synthetic cases): Parakeet WER 3.5%, p50 114 ms / p95 140 ms; Whisper WER 2.2%, p50 1115 ms. Kokoro first audio: 550 ms (ONNX CPU) → 178 ms (MLX + first-clause split). End-to-end synthetic (20 cases): wake word 20/20, WER 4.8%, end_of_turn 417 ms, stt 143 ms, first audio 178 ms, e2e p50 737 ms / p95 765 ms (budget 700). Speaker device adds ~46 ms not counted above. 38 tests pass.
- **Commit / PR:** be87170 (pushed to main)
- **Follow-ups:** First live run with the mic; train "Hey Tommy"; get end-of-turn under 300 ms; overnight false-trigger soak; echo cancellation; try Parakeet phrase boosting for names (Coldplay, Weeknd, Arijit).

### 2026-12-15 01:02 IST — Phase 0 scaffold: tooling, CI, ADRs, tracing, eval set
- **Phase:** 0
- **Type:** chore / feat / docs
- **Summary:** Set up the Python project, quality tooling and CI; wrote ADRs 0001–0005; defined the latency budget and per-turn trace format; added provider interfaces, the intent catalog and a 100-case seed eval set with a voice recording script. Recorded decision D4 (openWakeWord).
- **How it works:** `uv sync` builds `.venv` from `pyproject.toml` + `uv.lock`. Every pipeline stage will call `TurnTrace.mark(Stage.X)`; `check()` compares the gaps between marks with the budgets in `config.py` and flags slow stages. Wake word, STT and TTS are `Protocol` interfaces, so implementations can be swapped without touching callers. `evals/cases.yaml` labels each command with an `Intent`; the loader validates it with pydantic and tests ensure every intent is covered. pre-commit runs ruff + mypy before each commit; GitHub Actions runs lint, format, types and tests on macOS.
- **Tech used:** uv (env + deps + lockfile), hatchling (build), ruff (lint/format), mypy strict (types), pytest, pre-commit, GitHub Actions, pydantic (validation), PyYAML, numpy (audio frames), sounddevice + soundfile (mic recording / WAV).
- **Files:** `pyproject.toml`, `uv.lock`, `.python-version`, `.gitignore`, `.pre-commit-config.yaml`, `.github/workflows/ci.yml`, `README.md`, `tommy/` (`config.py`, `intents.py`, `app.py`, `telemetry/trace.py`, `audio/`, `wakeword/`, `stt/`, `tts/`, `eval/cases.py`), `evals/` (`cases.yaml`, `record.py`), `tests/`, `docs/adr/0000–0005`, `docs/design/latency-and-tracing.md`
- **Metrics:** 14 tests pass; ruff, ruff format, mypy strict all clean.
- **Commit / PR:** 4640ee4 (pushed to main)
- **Follow-ups:** Record eval audio; first push to GitHub and confirm CI passes; then Phase 1.

### 2026-12-15 00:52 IST — Decisions D1–D3: local speech, Spotify, flights + hotels
- **Phase:** 0
- **Type:** decision
- **Summary:** Speech-to-text and text-to-speech run locally on the Mac. Music service is Spotify. First booking flows are flights and hotels. Wake word engine (D4) still open.
- **How it works:** Local models run on the M3 through MLX (Apple's ML framework that uses the GPU and unified memory), so audio never leaves the Mac after the wake word. Spotify playback is driven through the desktop app with AppleScript; search uses the Spotify Web API.
- **Tech used:** Parakeet or Whisper on MLX (STT, to be benchmarked in Phase 1), Kokoro (TTS), AppleScript + Spotify Web API (music).
- **Files:** `PLAN.md` (§4 stack, §6 Phase 4, §9 decisions)
- **Metrics:** n/a
- **Commit / PR:** 4640ee4 (pushed to main)
- **Follow-ups:** Decide D4 (wake word engine). Benchmark Parakeet vs Whisper latency/WER on the seed eval set.

### 2026-12-15 00:47 IST — Project plan and tracker created
- **Phase:** 0
- **Type:** docs
- **Summary:** Added PLAN.md (goals, SLOs, architecture, stack, phases, evals, risks, open decisions) and this tracker.
- **How it works:** PLAN.md says what we build and why; TRACKER.md logs what changed and when. Each change ticks a box in PLAN.md and adds an entry here.
- **Tech used:** Markdown only.
- **Files:** `PLAN.md`, `TRACKER.md`
- **Metrics:** n/a
- **Commit / PR:** 4640ee4 (pushed to main)
- **Follow-ups:** Resolve open decisions D1–D4 in PLAN.md §9; start Phase 0 scaffold.
