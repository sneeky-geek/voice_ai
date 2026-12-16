# Tommy: Architecture

Tommy is a local-first voice assistant for macOS. You say the wake word and then talk
normally. It plays music, opens apps and sites, sets timers, searches and answers questions.

## 1. High-level design

```
Mic ─► Wake word ─► Listening ─► Speech-to-text ─► Brain ─► Text-to-speech ─► Speaker
                    (VAD + turn                     │
                     detection)            rules ───┴─── language model
                                             └─► Skills ◄─┘
                                       (apps, Spotify, web, timers)

On-screen orb (separate process) ◄── state, sound levels, captions
```

**Principles**
- **Local first:** speech and the default language model run on the Mac.
- **Fast path first:** clear commands use rules (~1 ms); only the rest reach the model.
- **Never block audio:** heavy work runs in background tasks and worker threads.
- **Validate before acting:** every action's arguments are checked first.
- **Measure everything:** each turn is timed and logged; evals catch regressions.

| Part | Technology | Decision |
|---|---|---|
| Wake word | openWakeWord ("Hey Jarvis" for now) | ADR 0004 |
| Speech detection | Silero VAD | |
| End of turn | Smart Turn v3 + word check | ADR 0011 |
| Speech-to-text | Parakeet on MLX | ADR 0001 |
| Language model | Qwen3.5 4B via Ollama; our fine-tuned 1.7B or Claude optional | ADR 0008, 0009, 0016 |
| Text-to-speech | Kokoro on MLX, voice `af_heart` | ADR 0006 |
| Music | Spotify Web API + AppleScript | ADR 0010 |
| Orb | WebGL page in a PyObjC window | ADR 0014 |

## 2. Low-level design

### 2.1 Voice loop (`tommy/pipeline.py`)
`VoiceLoop` is a state machine fed one 80 ms mic frame at a time.

| State | What happens | Next |
|---|---|---|
| IDLE | Check for the wake word | LISTENING |
| LISTENING | Buffer audio, detect end of turn | THINKING, or IDLE if silent |
| THINKING | Transcribe | SPEAKING, or LISTENING if the sentence sounds unfinished |
| SPEAKING | Stream the reply; watch for an interruption | LISTENING |

- **Conversation mode:** after a reply it listens 8 s without the wake word. It ends on
  silence, "thanks", or when music or a video starts.
- **Orb click (`tap()`):** interrupts while speaking, cancels while listening or thinking.

### 2.2 Deciding you've finished (`tommy/vad/`)
1. `level_gate.py` ignores speech over 18 dB quieter than your loudest frame.
2. After a 240 ms pause, `smart_turn.py` judges whether you sound finished; it rechecks
   every 400 ms, up to 2 s of silence.
3. `turn_text.py` waits longer if the words end on "from", "and", "the"…

### 2.3 Brain (`tommy/brain/`)
1. "Okay" or "cool" gets no reply, unless Tommy just asked a question.
2. `router/rules.py` handles clear commands, including "do X and Y".
3. Everything else goes to `LocalBrain` (Ollama), `TunedBrain` (our fine-tuned model) or
   `ClaudeBrain`.
4. The model calls a skill or answers in words. History keeps 12 turns, for 5 minutes.

### 2.4 Skills (`tommy/skills/`)
Each `Skill` has an intent, a description, a pydantic argument model and a handler. Rules
and the model share the same definitions. `assistant_unsupported` lets the model say it
can't do something.

Permission tiers: 0 safe, 1 changes state, 2 irreversible (will need a spoken "confirm";
for booking, not built yet).

### 2.5 Orb (`tommy/ui/`)
`overlay.py` samples the loop 30 times a second and sends JSON lines to `mac_host.py`,
which hosts `orb.html`. Clicks come back on stdout. If the orb crashes, Tommy carries on.

### 2.6 One turn: "open Chrome and search for YouTube"
1. The turn ends and Parakeet transcribes it.
2. The rules split it into `system.open_app` and `web.open_url`.
3. Both skills run; Kokoro speaks the confirmations.
4. The turn is logged and the follow-up window opens.

## 3. Data and privacy
- Secrets: macOS Keychain.
- Turn logs: `logs/turns.jsonl`, local only. Audio is kept only with `--save-audio`.
- With `--llm claude`, transcripts go to Anthropic; audio does not.

## 4. Quality
| Check | Command |
|---|---|
| Unit tests | `uv run pytest` |
| Single commands | `uv run python evals/run_evals.py` |
| Conversations | `uv run python evals/run_conversations.py` |
| Spoken audio | `uv run python evals/run_audio_evals.py` |

CI runs the tests and a check that the rules haven't regressed.

## 5. Known limits
- The default local model can use about 12 GB of memory, and its replies often take 2 s or
  more. The fine-tuned one is far lighter but gets more facts wrong.
- No echo cancellation, so music ends the conversation.
- No scrolling, clicking, messaging or booking yet.

## 6. Where it's going
- **In progress:** improving the fine-tuned model (`training/README.md`) until it can be
  the default.
- **Proposed:** Windows first, then an Android app.
