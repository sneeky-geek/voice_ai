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
| 2 | Brain and core skills | Not started | — | — |
| 3 | Quality and evals | Not started | — | — |
| 4 | Agentic tasks and booking | Not started | — | — |
| 5 | Memory and personalization | Not started | — | — |
| 6 | Productization | Not started | — | — |

---

## Log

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
