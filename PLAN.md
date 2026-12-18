# Project Tommy — Plan

> Personal voice assistant for macOS. Say "Hey Tommy" and it plays music, opens apps,
> searches YouTube and the web, and helps book things.

| Field | Value |
|---|---|
| Status | Phase 0 wrapping up (voice recordings pending); Phase 1 in progress |
| Owner | sneeky-geek |
| Created | 2026-12-15 |
| Target machine | MacBook, Apple M3, macOS 26 |
| Change log | See [TRACKER.md](TRACKER.md) |

This file is the single source of truth for **what** we are building and **why**.
[TRACKER.md](TRACKER.md) records **what changed and when**. When a decision in this plan
changes, update the plan and add a tracker entry that says so.

---

## 1. Goals and non-goals

### Goals (v1)
- Hands-free control of the Mac by voice, triggered by the wake word "Hey Tommy".
- Low latency: simple commands feel instant; open-ended requests start speaking in about a second.
- High command accuracy, measured against a test set of real spoken commands that keeps growing.
- Safe actions: nothing irreversible (payments, bookings, sending messages, deleting) happens without spoken confirmation.

### Non-goals (v1)
- Phone or multi-device use.
- Multiple users or voice identification.
- Fully autonomous payments.
- Smart home control (possible later phase).

### What "understands all commands" means
No assistant understands everything. We define coverage as the eval set (§7). Every
command Tommy gets wrong is added to it. When confidence is low, Tommy asks a short
clarifying question instead of guessing.

---

## 2. Targets (SLOs)

| Metric | Target | Measured by |
|---|---|---|
| Fast-path command: end of speech → action starts | p95 < 500 ms | Per-turn trace |
| LLM path: end of speech → first audio | p95 < 1.2 s | Per-turn trace |
| Wake word false triggers | < 1 per 8 hours of background audio | Overnight soak test |
| Wake word miss rate | < 5% | Eval set |
| Speech-to-text word error rate (your voice) | < 6% | Eval set |
| Intent accuracy | > 95% | Eval set |
| Task success (command completes correctly) | > 95% | Eval set |

### Latency budget (LLM path, target p50)

| Stage | Budget |
|---|---|
| End-of-turn detection (VAD + smart turn) | 200–300 ms |
| Speech-to-text final transcript | 100–150 ms |
| Intent router | < 10 ms |
| LLM time to first token | 300–500 ms |
| Text-to-speech time to first audio | ~100 ms |
| **Total** | **~0.7–1.0 s** |

The fast path skips the LLM entirely, which saves 300–500 ms.

---

## 3. Architecture

```
 Mic ─► Wake word ─► VAD + end-of-turn ─► Streaming speech-to-text
        "Hey Tommy"   detection             (partial transcripts)
                                                   │
                                                   ▼
                                       ┌──────────────────────┐
                                       │    Intent router     │
                                       │ 1. Fast path: rules  │──► Skill runs directly (~10 ms)
                                       │    + classifier      │
                                       │ 2. Everything else   │──► Claude with tools (streaming)
                                       └──────────────────────┘
                                                   │
                         ┌───────────────┬─────────┴─────┬────────────────┐
                         ▼               ▼               ▼                ▼
                    System skill    Media skill    Browser skill     Booking agent
                    (apps, volume,  (music,        (Chrome,          (Playwright,
                     timers)         YouTube)       search)           confirm each step)
                                                   │
 Speaker ◄─ Streaming text-to-speech ◄─ Response ◄─┘
   ▲
   └── Barge-in: start talking and Tommy stops speaking, then listens.
```

### Design principles
1. **Two paths.** Common commands (play, open, pause, volume, search) go through a
   deterministic router straight to a skill. Only the long tail reaches the LLM.
2. **Stream everything.** Speech-to-text, LLM and text-to-speech all stream; Tommy speaks
   the first sentence while the rest is still being generated.
3. **Skills are plugins.** Each skill declares a typed schema used by both the fast path and
   Claude's tool calls. Adding a capability means adding one module.
4. **Providers behind interfaces.** Speech-to-text, LLM and text-to-speech can each be swapped
   between cloud and local without touching other code.
5. **Measure every turn.** Each turn emits a trace with per-stage timings.
6. **Safe by default.** Skills have permission tiers; irreversible actions require confirmation.

### Permission tiers

| Tier | Examples | Behavior |
|---|---|---|
| 0 — Safe | Play music, volume, open app, search | Runs immediately |
| 1 — Changes state | Close app, create calendar event, fill a form | Runs, then says what it did; undo where possible |
| 2 — Irreversible | Book, pay, send a message, delete | Reads back the details and waits for "confirm" |

---

## 4. Tech stack

| Layer | Choice (default) | Fallback / alternative | Status |
|---|---|---|---|
| Language | Python 3.12, asyncio, `uv` | Swift for the menu bar shell (Phase 6) | Proposed |
| Pipeline framework | Own asyncio state machine (ADR 0007) | Pipecat | Decided |
| Wake word | openWakeWord, custom "Hey Tommy" + verifier on user's voice | Picovoice Porcupine | Decided — D4 |
| VAD / end of turn | Silero VAD + Smart Turn v3 (audio end-of-turn model) + word check for unfinished sentences (ADR 0011) | Fixed silence (`--turn silence`) | Implemented |
| Speech-to-text | Local: Whisper large-v3-turbo on MLX with words to expect (better with the user's accent and names; ~1 s) (ADR 0019) | Parakeet TDT 0.6B v2 on MLX (0.13 s) with `--stt parakeet`; cloud only if local misses SLOs | Decided — D1, revised |
| LLM | Local: Qwen3.5 4B via Ollama, free and offline (ADR 0009) | Claude Opus 5.5 with `--llm claude` (ADR 0008); gemma4:e4b (too much memory on 16 GB) | Decided — D5 |
| Text-to-speech | Local: Kokoro-82M on MLX via mlx-audio (ADR 0006) | kokoro-onnx (CPU, 3x slower); cloud only if local misses SLOs | Decided — D1 |
| Echo cancellation | Headphones (Phase 1), then Swift helper using macOS voice processing | — | Proposed |
| macOS actions | `open -a`, AppleScript/JXA via `osascript`, `shortcuts run` | — | Proposed |
| Music | Spotify Web API signed in as the user (OAuth PKCE) to find and start music on the Mac's Spotify app; AppleScript for pause/next (ADR 0010). Needs Premium. | Clicking Play through macOS Accessibility (free accounts) | Decided — D2 |
| Browser automation | Playwright on a persistent Chrome profile | Claude computer use | Proposed |
| Storage | SQLite | — | Proposed |
| Secrets | macOS Keychain | `.env` for local dev only, never committed | Proposed |
| Observability | OpenTelemetry traces + structured JSON logs | — | Proposed |
| Quality tooling | `ruff`, `mypy --strict`, `pytest`, pre-commit, GitHub Actions | — | Proposed |

---

## 5. Repository layout (proposed)

```
voice_ai/
├── PLAN.md                 # this file
├── TRACKER.md              # timestamped change log
├── README.md
├── pyproject.toml
├── tommy/
│   ├── audio/              # mic capture, playback, echo cancellation
│   ├── wakeword/
│   ├── stt/                # speech-to-text providers behind one interface
│   ├── tts/                # text-to-speech providers behind one interface
│   ├── router/             # fast-path rules
│   ├── brain/              # fast path + Claude client, prompt, tool loop
│   ├── skills/             # one module per skill, with schema + permission tier
│   ├── agent/              # multi-step browser / booking agent
│   ├── memory/             # SQLite: aliases, preferences, history
│   ├── telemetry/          # tracing, metrics, logs
│   └── app.py              # entry point
├── evals/
│   ├── audio/              # recorded commands (gitignored: personal voice data)
│   ├── cases.yaml          # utterance → expected intent / action
│   ├── record.py           # record your voice for each case
│   ├── bench_stt.py        # STT accuracy + latency, Parakeet vs Whisper
│   ├── e2e_synthetic.py    # full voice loop on real models, no mic
│   └── run_evals.py        # command accuracy + latency, router-only or with Claude
├── tests/
└── docs/
    ├── design/             # design docs
    └── adr/                # architecture decision records
```

---

## 6. Phases and milestones

Each phase ends with exit criteria. A phase is done only when its demo meets them.

### Phase 0 — Foundations (~1 week)
- [x] Repo scaffold: `uv`, `pyproject.toml`, `ruff`, `mypy`, `pytest`, pre-commit
- [x] GitHub Actions CI workflow (lint, type check, tests) — written, not yet run on GitHub
- [x] `docs/adr/` with ADR template; ADRs 0001–0005
- [x] Latency budget and trace format defined (`docs/design/latency-and-tracing.md`)
- [x] Provider interfaces: wake word, speech-to-text, text-to-speech
- [x] Intent catalog with permission tiers (`tommy/intents.py`)
- [x] Seed eval set: 100 labelled commands (`evals/cases.yaml`) + recording script
- [ ] Record your voice for the eval set (`uv run python evals/record.py`)
- [ ] First push; CI green on GitHub
- **Exit:** CI green on `main`; eval set checked in; open decisions resolved.

### Phase 1 — Voice loop MVP (~2 weeks)
- [x] Mic capture and playback (`tommy/audio/io.py`)
- [x] Wake word engine wired up, using stand-in "Hey Jarvis"
- [ ] Train custom "Hey Tommy" model + verifier on your voice (`docs/design/wake-word-training.md`)
- [x] VAD + end-of-turn detection (Silero + silence endpointer)
- [x] Local speech-to-text, Parakeet vs Whisper benchmarked (`evals/bench_stt.py`)
- [x] Text-to-speech streamed by sentence/clause (echo mode: Tommy repeats what you said)
- [x] Barge-in: say the wake word (speakers) or just talk (headphones)
- [x] Per-stage timing traces, logged to `logs/turns.jsonl`
- [x] End-to-end test on real models without a mic (`evals/e2e_synthetic.py`)
- [ ] First live run with your mic; tune thresholds
- [x] Cut end-of-turn time below 300 ms: Smart Turn v3, p50 281 ms (ADR 0011)
- [ ] Overnight false-trigger soak test
- [ ] Echo cancellation (Swift helper) so "just talk" barge-in works on speakers
- **Exit:** echo-path p95 end of speech → first audio < 700 ms; false triggers < 1 per 8 h.
- **Status (synthetic, 20 cases):** e2e p50 737 ms / p95 765 ms. Over budget only because
  end-of-turn waits 400 ms of silence (budget 300). STT 143 ms ✓, first audio 178 ms ✓.

### Phase 2 — Brain and core skills (~3 weeks)
- [x] Skill registry with typed schemas and permission tiers
- [x] Fast-path router: rules (59/85 eval commands, 0 wrong). Lightweight classifier deferred (ADR 0008)
- [x] Claude tool-calling loop for the long tail (ADR 0008)
- [x] Skills: open/quit apps, volume, timers
- [x] Skills: music play / pause / next / play specific song or playlist
- [x] Spotify playback fix: Web API sign-in (`--spotify-login`), Liked Songs (ADR 0010)
- [x] Skills: YouTube search and play in Chrome
- [x] Skills: web search and spoken answers (Claude web search)
- [x] Clarifying questions on low confidence (Claude asks; Tommy listens again without the wake word)
- [x] Local LLM (Qwen3.5 4B via Ollama) as the default; eval 77/85 (90.6%) (ADR 0009)
- [ ] LLM-path latency: tool call takes ~1.5 s on Qwen (target p95 < 1.2 s end to end)
- [ ] Free weather source, so weather is spoken instead of opening Google
- **Exit:** > 90% task success on eval set; fast-path p95 < 500 ms.

### Phase 3 — Quality and evals (starts ~1 week into Phase 2, then ongoing)
- [x] Eval harness replaying recorded audio with noise / variation (synthetic voices until recordings exist; ADR 0012)
- [x] Metrics: WER, intent accuracy, task success, latency p50/p95 per skill (`evals/reports/latest.md`)
- [x] CI gate: router regression gate in CI; audio + LLM gate (`--check`) run locally before commits
- [x] Process: `tommy --save-audio` + `evals/triage.py add` turn real failures into `real-NNN` cases
- [x] Loudness gate + trimming so background talk doesn't end turns late or reach speech-to-text
- [ ] Re-baseline on the user's own recordings (`evals/record.py`)
- **Exit:** dashboard / report per skill; all SLOs in §2 met.

**From user feedback (2026-12-15):**
- [x] Conversation mode: follow-ups without the wake word for 8 s after each reply; ends on "thanks"/"bye", silence, or when music starts (ADR 0013)
- [x] Smoother speech: levelled loudness, click-free sentence joins, voice samples to choose from; default voice `af_heart` (user's pick)
- [x] On-screen orb: breathes while listening, moves with Tommy's voice, click to interrupt (ADR 0014)
- [x] Conversation quality: no repeated actions, time/date, two-part requests, corrections, honest refusals; conversation eval (ADR 0015)
- [x] Fine-tuned 1.7B model as an option, `--llm tuned`: 2.3 GB, 0.3 s replies, accuracy level with Qwen (ADR 0016)
- [x] Notes, lists and "take notes" mode; reminders in the Mac's Reminders app (ADR 0017)
- [x] Timers kept by Tommy: change, cancel, time left, survive a restart (ADR 0018, replaces Clock timers)
- [x] Spotify turned down while listening; Whisper with words to expect (ADR 0019)
- [x] Session memory: action log, "Now:" and "Earlier:" lines, `assistant_history` (ADR 0020)
- [ ] Compare speech-to-text on the user's own saved recordings; tune or fine-tune for their accent
- [x] Fine-tuning round two: fixed its targets but broke timer lengths; round one kept (ADR 0016)
- [ ] Fine-tuning round three: notes and reminders, timer lengths worked out in code (prepared, not trained)
- [ ] Decide whether the tuned model becomes the default, after round three and real spoken use

### Phase 4 — Agentic tasks and booking (~3 weeks)
- [ ] Browser agent: Playwright on persistent Chrome profile, Claude plans steps
- [ ] Tier-2 confirmation flow (read back details, wait for "confirm")
- [ ] Official APIs where available; browser as fallback
- [ ] End-to-end booking flows for flights and hotels (D3): search, compare, fill details, confirm
- **Exit:** 3 flows complete end to end with confirmation; no card data stored.
- **Known limit:** sites with CAPTCHAs / bot detection stay semi-manual.

### Phase 5 — Memory and personalization (~2 weeks)
- [ ] Aliases ("my gym playlist"), contacts, preferences
- [ ] Short-term context ("play the next one", "open that")
- [ ] Voice command to clear memory
- **Exit:** alias and follow-up commands in eval set pass.

### Phase 6 — Productization (~2 weeks)
- [ ] Menu bar app (the listening indicator is done: the orb, ADR 0014)
- [ ] Launch at login, settings UI
- [ ] Offline mode using local models
- [ ] Threat model and privacy review; secrets in Keychain
- **Exit:** runs all day as a background app without manual restarts.

---

## 7. Quality and evaluation

- **Eval set** (`evals/cases.yaml`): each case has an audio file, the expected transcript,
  the expected intent and arguments, and the expected outcome.
- **Coverage:** quiet room, background music, fan/AC noise, fast speech, mumbled speech,
  ambiguous requests, follow-ups.
- **Metrics:** WER, intent accuracy, task success rate, latency p50/p95 per stage and per skill.
- **Regression gate:** CI runs the text-level evals on every PR; full audio evals run nightly
  or before merging changes to audio, STT, router or LLM prompts.

---

## 8. Engineering practices

- Trunk-based development: short-lived branches, PRs, CI must pass before merge.
- Conventional commits (`feat:`, `fix:`, `chore:`, `docs:`, `perf:`, `test:`).
- One ADR per significant decision in `docs/adr/`.
- Feature flags for new skills and providers.
- Every merged change gets a [TRACKER.md](TRACKER.md) entry.
- Weekly review of SLO metrics against §2.

---

## 9. Open decisions

| ID | Decision | Options | Recommendation | Status |
|---|---|---|---|---|
| D1 | Cloud vs local speech | Cloud default + local fallback / fully local | — | **Decided 2026-12-15: local STT and TTS** |
| D2 | Music service | Spotify / Apple Music | — | **Decided 2026-12-15: Spotify** |
| D3 | Priority booking services | Flights, restaurants, movies, cabs, … | — | **Decided 2026-12-15: flights and hotels** |
| D4 | Wake word engine | Porcupine / openWakeWord | — | **Decided 2026-12-15: openWakeWord** |
| D5 | LLM for non-fast-path commands | Claude API (billed) / local model | — | **Decided 2026-12-15: local `qwen3.5:4b` via Ollama, Claude optional (ADR 0009).** Fine-tuned `tommy-1.7b` optional since 2026-12-16 (ADR 0016) |

---

## 10. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Tommy hears itself / false triggers | Bad UX, accidental actions | Echo cancellation, headphones in Phase 1, soak tests |
| Cloud vendor latency spikes or outages | Slow or broken turns | Provider interfaces + local fallbacks, timeouts |
| Websites change or block automation | Booking flows break | Prefer official APIs, human confirmation, flow-level tests |
| Accidental irreversible actions | Money or data loss | Permission tiers, spoken confirmation, no stored card data |
| API cost creep | Ongoing expense | Fast path for common commands, prompt caching, usage tracking |
| Privacy (always-on mic) | Trust | On-device wake word, nothing sent before wake word, local storage |
