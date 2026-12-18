# Tommy: architecture

How Tommy works, from the big picture down to the code. Part 1 (high-level design) needs no
programming knowledge. Part 2 (low-level design) follows the code file by file. Unfamiliar
terms are in the [glossary](#glossary).

Why each choice was made is recorded in [docs/adr/](docs/adr/). What is planned is in
[PLAN.md](PLAN.md).

**Part 1: high-level design**
[1 What Tommy is](#1-what-tommy-is) ·
[2 The big picture](#2-the-big-picture) ·
[3 One request, start to finish](#3-one-request-start-to-finish) ·
[4 The ideas behind it](#4-the-ideas-behind-it) ·
[5 Technology](#5-technology) ·
[6 Speed](#6-speed) ·
[7 Privacy and safety](#7-privacy-and-safety)

**Part 2: low-level design**
[8 Processes and threads](#8-processes-and-threads) ·
[9 The voice loop](#9-the-voice-loop) ·
[10 Knowing when you've finished](#10-knowing-when-youve-finished) ·
[11 The brain](#11-the-brain) ·
[12 Language models](#12-language-models) ·
[13 Skills](#13-skills) ·
[14 Notes, reminders and timers](#14-notes-reminders-and-timers) ·
[15 Music and video](#15-music-and-video) ·
[16 Speaking](#16-speaking) ·
[17 The orb](#17-the-orb) ·
[18 When things go wrong](#18-when-things-go-wrong) ·
[19 Measuring and testing](#19-measuring-and-testing) ·
[20 Training our own model](#20-training-our-own-model) ·
[21 Changing Tommy](#21-changing-tommy) ·
[22 Known limits](#22-known-limits)

---

# Part 1: high-level design

## 1. What Tommy is

Tommy is a voice assistant for the Mac. You say the wake word ("Hey Jarvis" for now), then
talk normally. Tommy plays music and videos, opens apps and websites, changes the volume,
takes notes, sets timers and reminders, searches the web and answers questions.

Three goals shape the design:

- **Quick.** It should feel like talking to a person.
- **Local.** Speech and the default language model run on the Mac, free and offline.
- **Honest.** It does what it says it did, and says so when it can't.

## 2. The big picture

```mermaid
flowchart LR
    You([You]) -- voice --> Ears
    subgraph Mac[Your Mac]
        Ears["Ears<br/>wake word, turn detection,<br/>speech-to-text"]
        Brain["Brain<br/>rules first,<br/>then a language model"]
        Skills["Skills<br/>the actions Tommy can take"]
        Voice["Voice<br/>text-to-speech"]
        Orb["Orb<br/>on-screen animation"]
        Ears -- words --> Brain
        Brain -- action --> Skills
        Skills -- what happened --> Brain
        Brain -- reply --> Voice
    end
    Voice -- speech --> You
    Skills --> Apps["Mac apps:<br/>Spotify, Chrome,<br/>Reminders"]
    Skills --> Net["Internet, when needed:<br/>Spotify, YouTube, web search"]
```

| Part | Job | Code |
|---|---|---|
| Ears | Turn sound into words, and decide when you've finished talking | `tommy/wakeword/`, `tommy/vad/`, `tommy/stt/` |
| Brain | Work out what you want | `tommy/brain/`, `tommy/router/` |
| Skills | Do it | `tommy/skills/` |
| Voice | Say the reply | `tommy/tts/` |
| Orb | Show what Tommy is doing | `tommy/ui/` |
| Voice loop | Run all of the above in the right order | `tommy/pipeline.py` |

## 3. One request, start to finish

You say: *"Hey Jarvis … play something relaxing."*

```mermaid
sequenceDiagram
    actor You
    participant VL as Voice loop
    participant STT as Speech-to-text
    participant Brain
    participant LLM as Language model
    participant Skill as Music skill
    participant TTS as Text-to-speech
    You->>VL: "Hey Jarvis"
    VL-->>You: beep, orb appears
    You->>VL: "play something relaxing"
    Note over VL: short pause: has the user finished? yes
    VL->>STT: recorded audio
    STT-->>VL: text
    VL->>Brain: text
    Note over Brain: no rule matches: too vague
    Brain->>LLM: text and recent conversation
    LLM-->>Brain: action media_play, query "relaxing"
    Brain->>Skill: run it, after checking the arguments
    Skill-->>Brain: "Playing …"
    Brain->>TTS: reply
    TTS-->>You: spoken reply
    Note over VL: music is playing, so wait for the wake word
```

Had you said "pause", a rule would have matched and the language model would never have been
asked. That shortcut is called the **fast path**.

After most replies Tommy keeps listening for 8 seconds, so you can carry on without the wake
word.

## 4. The ideas behind it

1. **Rules first, model second.** Clear commands are matched by rules in about a millisecond.
   Only the rest pays for a language model.
2. **The model decides, code does the exact work.** A model is good at working out what you
   mean and bad at dates, copying and lists. So it picks an action, and ordinary code does
   the rest.
3. **Never block the ears.** Listening never waits for transcribing, thinking or speaking.
   That's what lets you interrupt.
4. **Answer, then do slow work.** "Okay, tomorrow at 5" is spoken while the reminder is still
   being saved. If saving fails, Tommy tells you.
5. **Check before acting.** Every action's arguments are validated first, whoever chose them.
6. **Every part can be swapped.** Speech, language model and voice each sit behind a small
   interface. That is the route to Windows and Android.
7. **Measure, don't guess.** Every turn is timed, and fixed tests catch things getting worse.

## 5. Technology

| Job | Technology | Why | Decision |
|---|---|---|---|
| Wake word | openWakeWord | Free, local, can learn "Hey Tommy" | ADR 0004 |
| Is someone speaking? | Silero VAD | Small and reliable | ADR 0007 |
| Have they finished? | Smart Turn v3 plus a word check | Silence alone cuts people off | ADR 0011 |
| Speech-to-text | Whisper large-v3-turbo on MLX, with words to expect | Better with accents and names; about 1 s | ADR 0019 |
| | Parakeet 0.6B on MLX (`--stt parakeet`) | About 0.13 s per command | ADR 0001 |
| Language model | Qwen3.5 4B through Ollama (default) | Free and offline | ADR 0009 |
| | Our fine-tuned 1.7B model (`--llm tuned`) | About 5x faster, far less memory | ADR 0016 |
| | Claude (`--llm claude`) | Most capable; billed per use | ADR 0008 |
| Text-to-speech | Kokoro on MLX, voice `af_heart` | Natural and quick | ADR 0006 |
| Music | Spotify Web API and AppleScript | Can start any song | ADR 0010 |
| Notes | SQLite | One file, saves instantly | ADR 0017 |
| Reminders | Mac Reminders app | Works when Tommy is closed | ADR 0017 |
| Timers | Kept by Tommy, saved in SQLite | Can be changed and cancelled | ADR 0018 |
| Orb | WebGL page in a small Mac window | Reusable on Windows | ADR 0014 |

MLX is Apple's library for running models on the Mac's graphics chip.

## 6. Speed

Time is counted from the moment you stop talking.

| Step | Target | Measured |
|---|---|---|
| Deciding you've finished | 300 ms | 285 ms, typical |
| Speech-to-text | 150 ms | 114 ms, typical |
| Rules | 10 ms | about 1 ms |
| Language model, whole reply | — | Qwen 1,602 ms, our model 294 ms (medians) |
| Text-to-speech, short sentence | 150 ms | 110–240 ms |
| **Whole turn** | 500 ms to act on the fast path; 1,200 ms to speak after using the model | 593 ms typical, 736 ms slow end (p95), over 12 scripted commands |

These were measured on an M3 Mac with 16 GB, in separate tests and partly with synthetic
speech, so the rows don't add up to the total. A busy Mac is slower.

**Where the delay comes from:** the pause while Tommy decides you've finished, and the
language model. That is why the fast path and the fine-tuned model matter most.

## 7. Privacy and safety

**What leaves the Mac**

| Data | Where it goes |
|---|---|
| Your voice | Nowhere |
| What you said, as text | Nowhere with the local models. To Anthropic with `--llm claude` |
| Music requests | Spotify |
| Video and web searches | YouTube or Google |
| Notes and lists | Nowhere with the local models |
| Reminders | Your other devices, if your Reminders app syncs with iCloud |

**What is stored on the Mac**

| Data | Where |
|---|---|
| Notes and lists | `~/Library/Application Support/Tommy/notes.db`, readable only by your user. Not encrypted. Removed notes are hidden, not erased |
| A log of every turn, with what was said and replied | `logs/turns.jsonl`. Includes the words of notes you speak |
| Audio of turns | Not kept, unless you use `--save-audio` |
| Spotify sign-in | The macOS Keychain |

**Permission tiers.** Every action has a tier: 0 is safe, 1 changes something, 2 can't be
undone. Tier 2 actions (booking, paying) must ask for a spoken "confirm". None exist yet, and
that confirmation step still has to be built.

---

# Part 2: low-level design

## 8. Processes and threads

```mermaid
flowchart TB
    subgraph T[Tommy process]
        EL["Main thread: event loop<br/>voice loop, brain, skills,<br/>wake word, VAD, Smart Turn"]
        PA["Audio threads (PortAudio)<br/>microphone and speaker"]
        TP["Worker threads<br/>slow blocking calls"]
        MX["One MLX thread<br/>speech-to-text, text-to-speech"]
        OT["Two orb threads<br/>send updates, receive clicks"]
        PA <--> EL
        EL --> TP --> MX
        EL <--> OT
    end
    OT <-- JSON lines --> OP[Orb process]
    EL <-- HTTP, localhost --> OL["Ollama process<br/>language model"]
    EL --> CH["Short-lived commands<br/>osascript, open, shortcuts"]
```

- **The main thread must never wait.** It handles a microphone frame every 80 ms. Anything
  slow is awaited or sent to a worker thread.
- **One MLX thread** (`mlx_thread.py`), because MLX models only work on the thread that loaded
  them. Speech-to-text and text-to-speech therefore take turns on the graphics chip.
- **The orb is a separate process**, because macOS wants windows on the main thread. If it
  crashes, Tommy carries on.

**Startup** (`app.py`): load the settings and models, warm everything up, open the microphone
and speaker, start the orb, then run the voice loop. `--text` skips all the audio and reads
typed commands instead.

## 9. The voice loop

`VoiceLoop` in `tommy/pipeline.py` is a state machine. `process_frame()` gets one 80 ms frame
at a time and does something different in each state.

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> LISTENING: wake word
    LISTENING --> THINKING: you finished talking
    LISTENING --> IDLE: nothing said
    THINKING --> LISTENING: sentence sounds unfinished
    THINKING --> SPEAKING: transcript ready
    THINKING --> IDLE: nothing understood
    SPEAKING --> LISTENING: reply done, or interrupted
    SPEAKING --> IDLE: music started, or you said bye
```

| State | What happens to each frame |
|---|---|
| IDLE | Checked for the wake word |
| LISTENING | Recorded, and checked for the end of your sentence |
| THINKING | Kept while the words are being checked, in case you carry on talking |
| SPEAKING | Checked for an interruption |

In code, SPEAKING starts as soon as there is a transcript, so it also covers the time the brain
takes to answer. You can therefore interrupt while Tommy is still working out a reply.

**A turn.** When you finish talking, `_respond()` starts as a background task: transcribe →
brain → text-to-speech → speaker. The result is a `TurnRecord` holding the words, the reply,
the timings and an outcome: `ok`, `no_speech`, `empty_transcript`, `cancelled` or `error`.

**Conversation mode** (`conversation.py`). After a reply Tommy listens again without the wake
word:

| Situation | How long it listens |
|---|---|
| Normal reply | 8 s |
| You are dictating notes | 45 s |
| You said "thanks", "bye" or "that's all" | Doesn't |
| Music or a video just started | Doesn't: it would hear the music as you |

The first 250 ms after Tommy speaks are ignored, so it doesn't hear its own echo.

**Interrupting.** Say the wake word or click the orb. The speaker goes silent within one audio
block, the running task is cancelled, and listening starts. With headphones,
`--barge-in speech` lets any speech interrupt.

**Announcements.** `announce()` lets background work speak, for example when a timer ends. It
waits until Tommy is idle.

## 10. Knowing when you've finished

The hardest part of a voice assistant: too eager and it cuts you off, too patient and it feels
slow. Three checks work together (`tommy/vad/`):

1. **Is it you?** `level_gate.py` ignores speech more than 18 dB quieter than your loudest
   moment, so a TV in the background doesn't count.
2. **Does it sound finished?** After a 240 ms pause, `smart_turn.py` listens to how the
   sentence ended and gives a probability. At 0.5 or more the turn ends. Otherwise it checks
   again every 400 ms, and gives up after 2 s of silence.
3. **Do the words look finished?** After transcribing, `turn_text.py` looks at the last word.
   If it is "from", "and", "the" or similar, Tommy waits 1.5 s more, at most twice.

`endpointer.py` combines the timing. It contains no audio code or models, so every case can be
tested exactly. One turn lasts at most 15 s.

## 11. The brain

`Brain.respond()` in `tommy/brain/__init__.py` takes your words and produces the reply as a
stream of text. It tries the cheapest option first:

```mermaid
flowchart TD
    A[Your words] --> B{Dictating notes?}
    B -- yes --> B1[Save as a point, stay silent]
    B -- no --> C{"Only 'okay', 'cool', …?"}
    C -- "yes, and Tommy didn't just ask something" --> C1[Say nothing]
    C -- no --> D{Does a rule match?}
    D -- yes --> D1["Fast path:<br/>run the skill, say its reply"]
    D -- no --> E[Ask the language model]
```

**The rules** (`tommy/router/rules.py`). `normalize()` lower-cases the text and strips
punctuation and fillers such as "can you". Each rule then either returns an action or passes.
Three details matter:

- **References go to the model.** "Play *that* again" depends on the conversation, so rules
  skip it. Fixed phrases like "turn it up" are allowed.
- **Two commands at once.** `route_all()` splits "open Chrome and search for cats", but only if
  both halves are clear commands. "Search for salt and pepper" stays whole.
- **When unsure, pass.** A wrong guess is worse than a slower answer.

**Memory.** Fast-path turns are passed to the model too, through `remember_fast_path()`.
Otherwise "no, I meant 15" would make no sense after a rule had set the timer. The chat is
forgotten after 5 minutes of quiet, but the facts are not (ADR 0020, `tommy/session.py`):

- Every action is logged in notes.db, for "what was that song earlier?" (`assistant_history`).
- Each new message ends with a **Now:** line built by code: the song playing, running timers,
  lists. "Pause it" and "cancel the timer" work even in a new conversation.
- When old turns are dropped or a new conversation starts, the first message gets an
  **Earlier:** line: what Tommy did in the last 3 hours, from the log.

**Listening.** While Tommy listens, Spotify is turned down to 25% (`tommy/ducking.py`), so the
microphone hears the user rather than the song.

## 12. Language models

All three have the same two methods, `respond()` and `remember_fast_path()`, so the rest of
Tommy doesn't know which one is running.

| | `local.py` (default) | `tuned.py` | `llm.py` |
|---|---|---|---|
| Model | Qwen3.5 4B | Our Qwen3-1.7B | Claude |
| Runs in | Ollama | Ollama | Anthropic's servers |
| Instructions | Long prompt plus a description of every action | Two sentences: the behaviour was trained in | Prompt plus action descriptions |
| Conversation kept | 12 turns | 6 turns | Whole conversation |
| Memory | 6–12.6 GB | 2.3 GB | None |
| Model calls per request | Up to 3 | 1 | Up to 6 |

**How the model acts.** It either writes words, which are spoken as they arrive, or asks for an
action. Our own model writes actions as plain lines:

```
> media_play {"query": "relaxing", "type": "playlist"}
```

`compact.py` defines that format. Training and the app both use it, so they can't drift apart.

**Keeping it honest**

- `assistant_unsupported` is an action like any other. Without it, small models pick the nearest
  action that exists, such as muting the Mac when asked to turn off the lights.
- Small slips by our model are repaired: a misspelled action name is matched to the closest
  real one, and an invalid optional argument is dropped. Anything else is ignored.
- If you interrupt, the conversation is kept and only the unfinished turn is replaced.

## 13. Skills

A skill is one thing Tommy can do. Each is a `Skill` object (`tommy/skills/base.py`):

| Field | Meaning |
|---|---|
| `intent` | Its name, from `tommy/intents.py` |
| `description` | Tells the model when to use it |
| `args_model` | The arguments and their allowed values |
| `handler` | The function that does the work |
| `expose_to_llm` | False if only rules may use it |

Rules and models share these definitions, so they can't disagree. `Skill.run()` checks the
arguments, records the call, runs the handler and turns any crash into "Sorry, that didn't
work."

**What exists today.** 22 actions the model can choose, plus 5 that only rules use.

| Group | Actions | File |
|---|---|---|
| Mac | open app, quit app, set volume, change volume, mute | `system.py` |
| Time | set timer; *rules only:* time and date | `system.py` |
| Music and video | play, pause, resume, next, previous, play video, search videos | `media.py` |
| Web | search, open website, "can't do that" | `web.py` |
| Notes | add note, add to list, add reminder, show, remove, take notes | `notes.py` |
| Conversation | *rules only:* confirm, cancel, help, thanks | `web.py` |

Flight and hotel actions have names in `intents.py` but no skill yet.

**`SkillContext`** carries what skills share: your exact words, the notes database, the way to
speak later, background tasks, and `dry_run`, which records actions without doing them. Its
defaults are harmless, so a test can't touch your real notes by accident.

**Touching the Mac** goes through `macos.py`, which runs `open`, `osascript` and `shortcuts`.
Having one doorway lets tests replace the whole Mac with a pretend one.

## 14. Notes, reminders and timers

You say: *"Jot down that the garage code is 4417."*

```mermaid
sequenceDiagram
    actor You
    participant Brain
    participant LLM as Language model
    participant NS as Note skill
    participant DB as notes.db
    You->>Brain: "Jot down that the garage code is 4417"
    Brain->>LLM: the words
    LLM-->>Brain: note_add, starts with "the garage code"
    Brain->>NS: run
    NS->>NS: copy your words from there to the end
    NS->>DB: save
    NS-->>You: "Noted."
```

The model only says where the note **starts**. Code copies the rest from your own words. So a
long note costs no extra time, and the model can't reword it. If the starting words aren't
found, the whole sentence is saved.

**Storage** (`tommy/notes.py`): one table holds notes and lists.

| Column | Meaning |
|---|---|
| `id` | Number, in the order added |
| `text` | Your words |
| `list` | Empty for a note, otherwise the list's name |
| `created` | When it was added |
| `removed` | When it was removed, or empty. Removed rows are hidden, not deleted |

**Dates** (`tommy/when.py`). The model passes on your words ("tomorrow at 5") and code works out
the date:

- With a day but no morning or afternoon, 8 to 11 means morning and other hours mean
  afternoon or evening.
- With no day, it takes the next time the clock shows that hour.
- With a day but no time, it uses 9 AM.
- If it isn't sure, it returns nothing and Tommy asks.

**Where things go**

| You say | Goes to | Works with Tommy closed |
|---|---|---|
| "Remind me tomorrow at 5" | Reminders app, through AppleScript | Yes |
| "Set a timer for 10 minutes" | A timer inside Tommy, saved in notes.db | Restarts with Tommy |

Timers live in `tommy/timers.py`; the skills (`tommy/skills/timers.py`) start, change, cancel
and report them. A new length replaces the latest timer if the user says it's a change
("make it 15", "I meant", "change the pasta timer") or it comes within a minute of the
timer starting. "Another" or "also" always starts a second one. When a timer ends, Tommy
shows a notification with a chime and says which one it was (ADR 0018).

**Take notes** sets `ctx.taking_notes`. Each sentence is then saved without the model until you
say "done", or until 90 seconds pass without a new point.

## 15. Music and video

**Starting a song** (`media.py`, `spotify.py`): search Spotify, find this Mac's Spotify player
(opening the app and waiting up to 10 s if needed), then play. Songs play directly; albums,
artists and playlists play as a whole so the music continues.

**Pause, next and previous** use AppleScript, which is local and quick.

**Signing in** happens once with `--spotify-login`. The long-lived key goes in the Keychain and
the short-lived one stays in memory. Starting a song needs Spotify Premium.

**YouTube**: `yt-dlp` finds the top result and Chrome opens it.

## 16. Speaking

1. Reply text arrives in pieces. `sentences.py` cuts it into sentences; the first cut may come
   at a comma, so speech starts sooner.
2. Kokoro turns each piece into sound, and short replies like "Noted." are kept for reuse.
3. `levels.py` evens out the loudness and fades the edges, so sentences join without clicks.
4. `Speaker` plays it from a buffer that can be emptied at any moment.

The first sentence plays while the next is still being made.

## 17. The orb

`overlay.py` looks at the voice loop 30 times a second and sends one line of JSON whenever
something changed:

```json
{"state": "speaking", "level": 0.0, "bands": [0.6, 0.4, 0.2], "you": "…", "tommy": "…"}
```

`mac_host.py` shows `orb.html` in a transparent window that never takes keyboard focus.
`level` is your voice while listening; `bands` are the low, middle and high parts of Tommy's
voice. A click comes back as the word `click` and calls `VoiceLoop.tap()`: interrupt if
speaking, cancel if listening or thinking.

## 18. When things go wrong

| Problem | What Tommy does |
|---|---|
| Ollama isn't running | Says so, and asks you to start it |
| Model not downloaded (Qwen) | Says which command to run |
| The model invents an action | Ignores it and says it didn't get that |
| Invalid arguments | Nothing runs; says it didn't get that |
| A skill crashes | Says it didn't work; the details go in the console |
| A reminder can't be saved | Speaks up, even though it has already answered |
| A notification can't be shown | Plays a chime instead |
| Spotify isn't connected | Opens Spotify and explains how to connect |
| The orb crashes | Carries on without it |
| The sentence made no sense | Asks "Sorry, what was that?" |

## 19. Measuring and testing

**Timing.** Each turn carries a `TurnTrace` (`telemetry/trace.py`) that is stamped at every
step. `config.py` sets a time budget for each step, and the console marks any step over budget
with `!`. Everything is appended to `logs/turns.jsonl`.

**Tests**

| Check | What it answers | Command |
|---|---|---|
| Unit tests | Does each piece work? | `uv run pytest` |
| Single commands | Is one command understood? | `uv run python evals/run_evals.py` |
| Conversations | Does it stay sensible over several turns? | `uv run python evals/run_conversations.py` |
| Spoken audio | Does it cope with noise? | `uv run python evals/run_audio_evals.py` |
| Whole voice loop | Does everything work together? | `uv run python evals/e2e_synthetic.py` |

The conversation test runs the real brain against a pretend Mac. Some conversations are marked
**blind**: nothing may be tuned on them, so their score stays honest.

On every push, GitHub runs the style checks, type checks, unit tests, and a check that the rules
haven't got worse. Tests that need models run on the Mac only.

## 20. Training our own model

```mermaid
flowchart LR
    A["make_data.py<br/>simulated conversations"] --> B["Drop anything close<br/>to a test sentence"]
    B --> C["train.py<br/>LoRA add-on<br/>on Qwen3-1.7B"]
    C --> D[Merge and shrink to 4-bit]
    D --> E[Load into Ollama]
    E --> F{Better on the tests?}
    F -- yes --> G[Use it]
    F -- no --> A
```

A pretend user talks to Tommy 6,000 times, and the model learns the right replies. Training
takes about 90 minutes on the Mac. The steps and the ideas behind them are in
[training/README.md](training/README.md).

The trained model only knows the actions it was trained on. Notes and reminders came later, so
today they need Qwen or Claude.

## 21. Changing Tommy

**Add a skill**
1. Name it in `tommy/intents.py`, with a tier if it isn't safe.
2. Write its arguments, handler and `Skill` entry in a file in `tommy/skills/`. If the file is
   new, list it in `tommy/skills/__init__.py`.
3. Add test cases in `evals/cases.yaml`; a unit test fails if an intent has none.
4. If people say it in fixed ways, add a rule in `tommy/router/rules.py`.
5. Add examples in `training/`, so our own model can learn it in the next round.

**Swap a part.** Write a class with the same methods, then choose it in `app.py`:

| Part | Interface |
|---|---|
| Speech-to-text | `SpeechToText` |
| Text-to-speech | `TextToSpeech` |
| Wake word | `WakeWordDetector` |
| Language model | `LanguageModel` |

**Settings** are all in `tommy/config.py`, with a comment on each. The common ones have command
line options: see `uv run tommy --help`.

**Moving to Windows or Android.** The voice loop, brain, rules, notes and dates don't depend on
the Mac. These parts do, and need replacements: `macos.py`, `reminders.py`, `mac_host.py`, the
Spotify pause and skip controls, and the MLX speech models.

## 22. Known limits

- Qwen can use 12 GB of memory, which strains a 16 GB Mac.
- Our own model is weak on facts and doesn't know notes or reminders yet.
- Tommy can't hear you well over its own music (no echo cancellation), so playing music ends
  the conversation.
- The wake word is "Hey Jarvis" until "Hey Tommy" is trained.
- It can't scroll, click, send messages or book anything yet.
- Reading reminders aloud takes about a second, because the Reminders app is slow to ask.

## Glossary

| Term | Meaning |
|---|---|
| ADR | Architecture decision record: a short note on one decision and why it was made |
| AppleScript | Apple's language for controlling Mac apps |
| Barge-in | Interrupting Tommy while it speaks |
| Fast path | Handling a command with rules, without the language model |
| Fine-tuning | Teaching an existing model one particular job |
| Intent | The name of something you might want, such as `media.play` |
| LLM | Large language model |
| LoRA | Fine-tuning by training a small add-on instead of the whole model |
| MLX | Apple's library for running models on the Mac's graphics chip |
| Ollama | An app that runs language models on your computer |
| p50, p95 | Half of turns are faster than p50; 95% are faster than p95 |
| Quantising (4-bit) | Storing a model less precisely, so it's smaller and faster |
| STT, TTS | Speech-to-text, text-to-speech |
| Turn | One exchange: you speak, Tommy answers |
| VAD | Voice activity detection: is someone speaking? |
