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
| 3 | Quality and evals | In progress | 2026-12-15 | — |
| 4 | Agentic tasks and booking | Not started | — | — |
| 5 | Memory and personalization | Not started | — | — |
| 6 | Productization | Not started | — | — |

---

## Log

### 2026-12-19 02:03 IST — Music turned down while listening, Whisper with words to expect, session memory
- **Phase:** 4
- **Type:** decision
- **Summary:** For the user's Indian English accent and smoother conversations: Spotify is turned down while Tommy listens; Whisper large-v3-turbo is now the default speech-to-text, with a list of words to expect; and code now keeps the facts of a session (an action log, a "Now:" line, an "Earlier:" line and a new `assistant_history` action), so memory no longer depends on the chat text alone (ADRs 0019, 0020).
- **How it works:** `MusicDucker` lowers Spotify's own volume to 25% when listening starts and restores it when the turn ends (also on a false wake, a cancel and shutdown); changes run in order in the background. `WhisperSTT` passes a prompt of fixed words plus live ones (list items, timer names, songs played in the last day) and drops text invented from the prompt. Every skill that acts is logged in notes.db; `session.now_line()` builds "Now: Spotify playing …; pasta timer, 9 minutes left; shopping list: …" from live state, added to each new message; `session.earlier()` adds "Earlier: played …; opened … (time)" when old turns are dropped or a new conversation starts. `PlaybackWatch` now reads the current song too. Also fixed: Spotify search asked for 1 result, and with limit=1 Spotify returns Starboy for "blinding lights"; it now asks for 10 and picks the best name match (remixes, covers and slowed versions only if asked for). The ducking script used the AppleScript keyword `before` as a name and never compiled; a test now compiles both scripts. The notes database connection is shared across threads (SQLite is built serialized), because Whisper reads its hints on its own thread; this crashed the first start-up. Turn audio saving is on. Round three's training data teaches the "Now:" line (what's playing, cancelling a timer that started before the chat) and `assistant_history`.
- **Tech used:** mlx-whisper (initial prompt), AppleScript (Spotify volume and current track), SQLite, regex rules.
- **Files:** tommy/ducking.py, tommy/session.py, tommy/skills/history.py, tommy/stt/whisper.py, tommy/notes.py, tommy/pipeline.py, tommy/conversation.py, tommy/brain/{local,llm,tuned,compact}.py, tommy/skills/base.py, tommy/intents.py, tommy/router/rules.py, tommy/config.py, tommy/app.py, training/{make_data,words,train}.py, tests/test_{ducking,session}.py, docs/adr/0019, docs/adr/0020
- **Metrics:** Speech-to-text, 24 commands in three Indian English macOS voices: Parakeet 3 wrong words at 0.13 s; Whisper 2 at 0.92 s; Whisper with hints 0 at 0.99 s ("The Weeknd" aside). Training data: 7,601 examples, 63% with a "Now:" line, longest 387 tokens. Qwen 3.5 4B conversations: 146/174 turns (84%), the same rate as before (125/148). In 7 replies Qwen copied a "Now:" or "Earlier:" line into its answer; `EchoGuard` now keeps those from being spoken or remembered.
- **Commit / PR:** not committed yet
- **Follow-ups:** compare speech-to-text on the user's saved recordings; duck YouTube in Chrome too; train round three.

### 2026-12-18 02:05 IST — Timers kept by Tommy: change, cancel, time left
- **Phase:** 4
- **Type:** decision
- **Summary:** "Make it eight minutes" started a second timer, because timers ran in the Clock app and Clock can't stop or change a timer from outside. Tommy now keeps timers itself, so they can be changed, cancelled and checked by voice. Replaces the Clock timers of ADR 0017 (ADR 0018).
- **How it works:** Each timer is an asyncio task plus a row in a new `timers` table in notes.db; on start Tommy restarts the ones still running and mentions any that ended in the last 15 minutes. `timer_set` replaces the latest timer when the user says it's a change ("make it", "I meant", "change the pasta timer") or within a minute of the timer starting; "another"/"also" always adds one. New actions `timer_cancel` (latest, by name, or all) and `timer_show` (time left), with rules for the common phrasings. When a timer ends: a notification with a chime, and Tommy says which one. The Tommy Timer shortcut, its generator and the Clock code are removed. Round three's training data gains timer cancel, check and change examples.
- **Tech used:** asyncio, SQLite, AppleScript `display notification`, regex rules.
- **Files:** tommy/timers.py, tommy/skills/timers.py, tommy/notes.py, tommy/skills/base.py, tommy/intents.py, tommy/router/rules.py, tommy/app.py, tommy/brain/local.py, training/make_data.py, training/words.py, tests/test_timers.py, evals, README.md, ARCHITECTURE.md, docs/adr/0018
- **Metrics:** Qwen 3.5 4B: new timer conversation 5/5, corrections 4/4. Router fast path 70/70 correct. Training data: 7,603 examples, including 57 cancel, 38 time-left and 29 change-by-name turns.
- **Commit / PR:** not committed yet
- **Follow-ups:** retrain round three so the fine-tuned model knows timer_cancel and timer_show.

### 2026-12-18 01:41 IST — Fixes from a live session: notes, reminders, music, speed
- **Phase:** 4
- **Type:** fix
- **Summary:** A 13-minute live session (logs/turns.jsonl) showed slow replies, a parking spot that was never really saved, a made-up reminder time, a wrong list item that stayed, a timer "change" that wasn't, and a song request with "uh" in it playing the wrong song. Each one is fixed or now handled.
- **How it works:** The local model's history no longer changes on every turn: the time is stamped onto each message once, when it's added, and old turns are dropped in halves instead of one at a time, so Ollama can reuse what it already read. "Note down my parking spot?" with nothing after it now asks what to write instead of saving the question. Questions about the user's own things search notes before saying "I don't know". A reminder time the user never said is dropped. Hesitation sounds ("uh", "um") are removed anywhere in a sentence, not just at the start, and from music searches. Note-taking mode starts only when the user asks for it, and "thank you" ends it. Follow-up listening also counts music already playing in Spotify, not only music Tommy started. Durations understand "half an hour", "a quarter of an hour", "two and a half minutes", "a couple of minutes".
- **Tech used:** Python regex (new tommy/fillers.py, shared by the router and the music skill), Ollama prompt reuse, AppleScript (Spotify player state, checked without launching Spotify).
- **Files:** tommy/brain/local.py, tommy/router/rules.py, tommy/fillers.py, tommy/skills/media.py, tommy/skills/notes.py, tommy/conversation.py, tommy/app.py, tommy/spoken_numbers.py, tests
- **Metrics:** Replayed session: replies grew 0.3 s → 3–4 s over the conversation before; about 0.5 s (spoken) and 1.7–2.2 s (actions) after. All tests, ruff, mypy (97 files) and the router check pass.
- **Commit / PR:** not committed yet
- **Follow-ups:** speech while Tommy is thinking is still dropped (the "for eight minutes" cut-off); a corrected reminder time makes a second reminder; timers can't be stopped or changed; music can false-trigger the wake word ("hey tommy" model plus a verifier); turn on save_turn_audio to study mishearings.

### 2026-12-18 00:30 IST — Fine-tuning round three prepared (not trained)
- **Phase:** 3
- **Type:** feat
- **Summary:** New examples and code so the tuned model can do notes, lists, reminders and dictation, set timers of the right length, and search rather than guess year-specific facts. Training has not been run.
- **How it works:** The model now writes a timer's length in the user's words and `to_skill()` in the tuned brain converts it with `parse_duration`; history shows it back the same way (`to_model()`). The simulator gained 18 moves for notes, lists and reminders, keeps all world state consistent when a line is rejected, and never teaches repeating a save. When dictation ends, Tommy tells the model ("Saved 3 points.") without the dictated words. `parse_duration` now understands "a quarter of an hour", "two and a half minutes" and "a couple of minutes", and no longer reads the "hr" in "three" as hours.
- **Tech used:** the existing simulator and MLX trainer; no new libraries.
- **Files:** tommy/brain/tuned.py, tommy/brain/__init__.py, tommy/spoken_numbers.py, training/make_data.py, training/words.py, training/train.py, tests/test_tuned_brain.py, tests/test_router.py, docs/adr/0016-fine-tuned-local-model.md, training/README.md, PLAN.md
- **Metrics:** 7,602 training and 401 validation examples (round two: 5,700 and 300), longest 355 tokens; 1,901 steps, about 135 minutes. Router 64/64.
- **Commit / PR:** not committed yet
- **Follow-ups:** train and test round three (asks first); "Sorry, 8" after a reminder adds a second reminder instead of moving the first.

### 2026-12-16 13:25 IST — Fine-tuning round two: results
- **Phase:** 3
- **Type:** decision
- **Summary:** Round two (same settings, new examples aimed at round one's mistakes) scored 45/50 on unseen conversations (round one 43), 90/98 on older ones (92) and 82/88 single commands (79). It set wrong timer lengths and named the wrong people, so round one stays the tuned model.
- **How it works:** Each model ran every conversation three times through Ollama; the misses were identical each time. Also adds `_repair` in the tuned brain (near-miss action names fixed, invalid optional arguments dropped) and 50 unseen conversation lines (blind2).
- **Tech used:** mlx-lm LoRA, Ollama int4.
- **Files:** tommy/brain/tuned.py, evals/conversations.yaml, evals/run_conversations.py, evals/run_evals.py, training/make_data.py, training/words.py
- **Metrics:** training 98.4 min, peak 5.2 GB. Qwen3.5 4B for comparison: 42/50, 90/98, 81/88.
- **Commit / PR:** not committed yet
- **Follow-ups:** round three.

### 2026-12-16 13:05 IST — Detailed design document
- **Phase:** 3
- **Type:** docs
- **Summary:** ARCHITECTURE.md now explains the whole system: a plain-language high-level design, then a low-level design that follows the code, with seven diagrams and a glossary.
- **How it works:** Written from the code rather than from memory. The diagrams are text (Mermaid), so they are versioned and reviewed like code.
- **Tech used:** Markdown and Mermaid, which GitHub draws automatically.
- **Files:** ARCHITECTURE.md, README.md
- **Metrics:** n/a
- **Commit / PR:** e611aeb
- **Follow-ups:** update the model results after fine-tuning round two.

### 2026-12-16 12:25 IST — Notes, lists and reminders by voice
- **Phase:** 5 (user request, brought forward; ADR 0017)
- **Type:** feat
- **Summary:** Tommy can write notes and lists, take dictated points until you say "done", and save reminders in the Mac's Reminders app. Timers start in the Clock app through a shortcut, or inside Tommy without it.
- **How it works:** The model picks one of six actions. For a note it gives only the first few words and code copies the rest from what was heard, so long notes cost no extra time. Code turns "tomorrow at 5" into a date and says it back. Reminders are sent to the Mac after Tommy has answered, and Tommy speaks up if that fails. While taking notes the model is skipped and the mic waits 45 s between points. Short replies such as "Noted." are kept as ready audio.
- **Tech used:** SQLite (built into Python), AppleScript for Reminders, macOS Shortcuts for Clock.
- **Files:** `tommy/notes.py`, `tommy/when.py`, `tommy/spoken_numbers.py`, `tommy/skills/notes.py`, `tommy/skills/reminders.py`, `scripts/make_timer_shortcut.py`, `shortcuts/`, `tests/test_notes.py` (all new); brain, pipeline, timer skill, Kokoro, config and app changes; `evals/cases.yaml`, `evals/conversations.yaml` (blind3), `docs/adr/0017-notes-and-reminders.md`
- **Metrics:** real Reminders app, with training running: save 0.7 s, read 1.4 s, tick off 0.8 s, none of which delays the reply when saving. Clock timers: 5, 6 and 7 s timers recorded correctly; 0.35 s to start, 5 s the first time. Accuracy with the language model not measured yet.
- **Commit / PR:** a33adbe
- **Follow-ups:** make the shortcut import without the manual step; measure on Qwen; teach the tuned model in round three; try dictation by voice.

### 2026-12-16 07:16 IST — A small language model fine-tuned for Tommy
- **Phase:** 3 (ADR 0016)
- **Type:** feat
- **Summary:** Trained our own 1.7B model on simulated Tommy conversations. It replies about five times faster than Qwen3.5 4B and uses far less memory, with about the same accuracy. Optional for now: `uv run tommy --llm tuned`.
- **How it works:** `training/make_data.py` plays a pretend user and writes 6,000 examples (conversation so far → right reply), dropping any that resemble an eval sentence. `training/train.py` trains a small LoRA add-on on Qwen3-1.7B, counting mistakes only on Tommy's replies. The add-on is merged, shrunk to 4-bit and loaded into Ollama. `TunedBrain` sends the same short prompt used in training and reads back text or `> action {json}` lines.
- **Tech used:** mlx-lm (LoRA on Apple GPUs), Qwen3-1.7B (Apache 2.0), Ollama raw mode with int4 weights.
- **Files:** `training/` (new), `tommy/brain/compact.py` (new), `tommy/brain/tuned.py` (new), `tommy/config.py`, `tommy/app.py`, `evals/run_conversations.py`, `evals/run_evals.py`, `tests/test_tuned_brain.py`, `pyproject.toml`, `docs/adr/0016-fine-tuned-local-model.md`, PLAN.md, README.md, ARCHITECTURE.md
- **Metrics:** Qwen3.5 4B → tuned: conversations 90/98 → 92/98; single commands 81/88 → 79/88; median conversation reply 1602 → 294 ms; memory 6.1–12.6 → 2.3 GB. Training took 100 min at 5.3 GB peak; validation loss 5.66 → 0.018. Tests 320.
- **Commit / PR:** db424d3
- **Follow-ups:** try it in real spoken conversations; round two on weak spots (unclear fragments, "play it", complaints); allow only valid actions in its output; new blind test sentences.

### 2026-12-16 01:54 IST — Fix: Tommy repeated actions and gave poor answers in conversation
- **Phase:** 3 (user feedback; ADR 0015)
- **Type:** fix + test
- **Summary:** In a real conversation Tommy redid old actions on "okay", didn't know the time, did half of two-part requests and made excuses when corrected. Added a conversation test built from that session and fixed the causes.
- **How it works:** Acknowledgements get no reply unless Tommy just asked a question. Time, date, known websites and "do X and Y" run as rules. The prompt is now a decision list, with an explicit "can't do that" action for requests no skill covers. Interrupting keeps the conversation (it used to wipe it); history is capped at 12 turns. "No, I meant pizza" is no longer taken as cancel. Claude option: unique tool names, and no fallback setting for Haiku (not tested against the live API).
- **Tech used:** regex rules, Qwen3.5 4B via Ollama, YAML conversation tests.
- **Files:** `tommy/brain/`, `tommy/router/rules.py`, `tommy/conversation.py`, `tommy/skills/` (`sites.py` new), `tommy/intents.py`, `evals/conversations.yaml`, `evals/run_conversations.py` (new), `evals/cases.yaml`, `evals/baselines/router.json`, tests, `docs/adr/0015-conversation-quality.md`, PLAN.md, README.md
- **Metrics:** conversation turns right 30/48 (62%) → 46/48; 71/75 (95%) including 27 turns written after tuning (22/27 on first try, two of those misses were scorer errors). Single commands 92% → 92%. Median reply in the conversation test 1.7 s → 1.4 s (different mix of turns). Swap was nearly full (12.9 of 13.3 GB) during the run.
- **Commit / PR:** db424d3
- **Follow-ups:** smaller build of the local model or Claude Haiku for better answers and speed; scrolling and clicking (the user tried "scroll down"); ignore misheard fragments.

### 2026-12-16 01:33 IST — Default voice is now af_heart
- **Phase:** 3 (user feedback)
- **Type:** decision
- **Summary:** Tommy speaks with `af_heart` by default instead of `am_michael`, as the user chose. `--voice` still overrides it.
- **How it works:** one setting, `tts_voice` in `tommy/config.py`. The loudness levelling applies as before.
- **Tech used:** Kokoro-82M; `af_heart` is its top-rated voice (A, vs C+ for `am_michael`).
- **Files:** `tommy/config.py`, `scripts/voice_samples.py`, PLAN.md
- **Metrics:** n/a
- **Commit / PR:** db424d3
- **Follow-ups:** none

### 2026-12-16 01:28 IST — On-screen orb: breathing, voice-reactive, clickable
- **Phase:** 3 (user feedback; ADR 0014)
- **Type:** feat
- **Summary:** An animated orb appears at the bottom of the screen whenever Tommy is active. It breathes while listening, swirls while thinking and moves with Tommy's voice while speaking, with captions. Clicking it interrupts or cancels.
- **How it works:** The orb is a separate process, so drawing can't delay the voice loop. A thread reads the loop's state, mic loudness and captions, plus the audio block the speaker is playing, 30 times a second. It splits that audio into low, middle and high bands (FFT) and sends changes as JSON lines. The page smooths them and draws with a WebGL shader. `VoiceLoop.tap()` handles clicks: interrupt while speaking, cancel while listening or thinking. The window never takes keyboard focus and only the orb catches clicks.
- **Tech used:** WebGL in a web page (reusable in the Windows app), PyObjC `NSPanel` + `WKWebView` for the Mac window, numpy FFT, JSON over stdin/stdout.
- **Files:** `tommy/ui/` (new: `orb.html`, `overlay.py`, `mac_host.py`, `demo.py`), `tommy/pipeline.py` (`tap`, `captions`, `mic_db`), `tommy/audio/io.py` (`now_playing`), `tommy/app.py` (`--no-orb`, `--orb-demo`), `tommy/config.py`, `pyproject.toml`, tests, `docs/adr/0014-on-screen-orb.md`, PLAN.md, README.md
- **Metrics:** orb ready in 0.4 s; about 33% of one CPU core while visible (three processes), none while idle; about 160 MB memory. Tests 282 → 292.
- **Commit / PR:** db424d3
- **Follow-ups:** watch it in a real spoken conversation; Windows host (WebView2); captions timed to the audio instead of an estimated pace.

### 2026-12-15 12:13 IST — Conversation mode and smoother speech
- **Phase:** 3 (user feedback; ADR 0013)
- **Type:** feat + fix
- **Summary:** You can now talk to Tommy back and forth: after each reply it keeps listening for 8 seconds without the wake word. The voice is levelled and joins sentences without clicks, and a sample script lets you pick a smoother voice. Found that the local model uses 12.6 GB of the Mac's 16 GB, which forces swapping and can make audio stutter.
- **How it works:** *Conversation:* when a reply finishes, the loop goes straight back to listening (no beep) with an 8 s no-speech window instead of returning to the wake word; each reply opens a new window. Same VAD, loudness gate, Smart Turn and word check, so no extra cost. Mic audio from the first 250 ms after Tommy stops is dropped (room echo of its own voice). It ends when you go quiet, say "thanks" / "that's all" / "bye" / "go to sleep", only say "hmm", or when an action starts music or a video (`PlaybackWatch` looks at the skills the turn called), because the mic would hear the music as you. "Hey Jarvis, …" said mid-conversation is stripped. *Voice:* each sentence is scaled to -20 dBFS (peaks capped at -1 dBFS) with 6 ms fades, so voices and sentences are equally loud and join cleanly; speaker buffer 24 → 33 ms. Measured first: no clipping, no underruns when idle; the default voice is one of Kokoro's lowest-rated.
- **Tech used:** Kokoro voice blending (mlx-audio averages comma-separated voice styles), numpy levelling, sounddevice; regexes for goodbye/filler/wake phrases; the existing endpointer with a per-turn no-speech timeout.
- **Files:** `tommy/conversation.py` (new), `tommy/pipeline.py`, `tommy/vad/endpointer.py`, `tommy/tts/levels.py` (new), `tommy/tts/kokoro.py`, `tommy/audio/io.py`, `tommy/config.py`, `tommy/app.py` (`--no-conversation`, `--followup-s`), `tommy/telemetry/turn_log.py`, `scripts/voice_samples.py` (new), `evals/e2e_synthetic.py` (`--conversation`), tests, `docs/adr/0013-conversation-mode.md`, PLAN.md, README.md
- **Metrics:** end-to-end on real models, 12 commands as one conversation (wake word once): 12/12 turns completed, WER 3.0%, end of turn p50 285 ms, Tommy's own voice never taken for the user; e2e p50 593 / p95 736 ms. All 10 voice samples within 2 dB of -20 dBFS (were spread across 6 dB). Qwen3.5 4B: 12.6 GB loaded at 4K or 8K context (context size makes no difference); swap ~12 GB used. Tests 248 → 282.
- **Commit / PR:** bc00fa3 (pushed to main)
- **Follow-ups:** user picks a voice from the samples (default unchanged until then); smaller local model build to stop swapping; speech barge-in during conversations needs echo cancellation (macOS voice processing).

### 2026-12-15 09:21 IST — Phase 3: audio eval harness, background-talk fix, regression gates
- **Phase:** 3
- **Type:** feat + fix + test (ADR 0012)
- **Summary:** Tommy can now be measured the way it's used: every command spoken aloud, in a quiet room, in noise and with people talking in the background, through the real models, with a report per skill against the PLAN targets. Building it exposed and fixed two hearing bugs. CI now fails if the fast-path rules regress, and real mistakes can be turned into permanent test cases.
- **How it works:** *Audio eval:* each of the 85 commands is spoken by Kokoro in one of 6 voices (American/British) at 3 speeds (your recordings replace these automatically once they exist), padded, then mixed with pink noise (15 dB) or 3-person babble (20 dB). Frames go through the same VAD, loudness gate, Smart Turn and word check as the live loop, then Parakeet, then the brain in dry run, then Kokoro for time to first audio. Output: JSON plus a Markdown report (by condition, path, skill; wrong cases listed), and `--check` against `evals/baselines/audio.json` (accuracy −2 pts, WER +1.5 pts, latency +25%, any new cut-off). *Background-talk fix:* a speech frame only counts as you if it's within 18 dB of your loudest frame in the turn, so quiet background talk no longer keeps the turn open; when the turn ends, the clip sent to speech-to-text is trimmed to your speech, judged against the turn's final loudest level. *Cut-off fix:* a stray one-frame blip inside a real pause no longer restarts it, but normal gaps between words still reset the pause immediately (an earlier version of this change let word gaps add up to a "pause", which the eval caught: 20 cut-offs → 8). *CI gate:* the 85 text commands through the rules with a fixed app list vs `evals/baselines/router.json`. *Triage:* `tommy --save-audio` keeps each turn's clip in `logs/turn_audio/` (off by default, never committed); `evals/triage.py add <turn>` makes it case `real-NNN` with its audio.
- **Tech used:** numpy (noise generation and SNR mixing), soundfile (WAV), Kokoro on MLX (synthetic voices, now with per-call voice and speed), Silero VAD, Smart Turn v3, Parakeet, Ollama + Qwen3.5 4B; GitHub Actions for the router gate.
- **Files:** `evals/run_audio_evals.py`, `evals/triage.py`, `evals/run_evals.py` (`--check`, `--save-baseline`, `--fixed-apps`), `evals/baselines/`, `evals/reports/latest.md`, `tommy/eval/audio.py`, `tommy/eval/report.py`, `tommy/eval/fixtures.py`, `tommy/eval/scoring.py`, `tommy/vad/level_gate.py`, `tommy/vad/endpointer.py`, `tommy/pipeline.py`, `tommy/telemetry/turn_log.py`, `tommy/tts/kokoro.py`, `tommy/config.py`, `tommy/app.py` (`--save-audio`), `.github/workflows/ci.yml`, tests, `docs/adr/0012-audio-eval-harness.md`, PLAN.md, README.md
- **Metrics:** full audio eval, 85 commands × 3 conditions, synthetic voices, local model. First run → after fixes: accuracy 75.3% → **78.8%** (target 95%), clean WER 8.7% → **6.3%** (target 6%), cut-offs 20 → **8**, missed 0. Babble at 20 dB went from mostly transcribing the background to 78.8% (same as clean). End of turn p50 255 ms. Fast path p50 370 / p95 938 ms (target p95 500); LLM path first audio p50 2.1 s / p95 5.3 s (target 1.2 s); p95s inflated by memory swap during the run. Of 54 errors: 26 misheard (names: "the Weeknd" → "the weakened", "Arijit" → "Arajit", "Despacito", "liked songs" → "light songs", "pause" → "Bose"), 22 understood wrong by the LLM (9 are weather/news, which the local model can't answer by design), 6 cut-offs (a synthetic British voice pauses mid-sentence). Router gate 59/85 handled, 0 wrong. Tests 223 → 248.
- **Commit / PR:** bc00fa3 (pushed to main)
- **Follow-ups:** record your voice and re-baseline (synthetic voices are optimistic on accents, pessimistic on names); speech-to-text vocabulary hints for artist names and "liked songs"; free weather source; LLM-path speed; memory pressure (Qwen 7.4 GB + speech models on 16 GB swaps).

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
