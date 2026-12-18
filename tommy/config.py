"""Runtime settings and the latency budget (PLAN.md section 2)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from tommy import models
from tommy.notes import DEFAULT_PATH
from tommy.telemetry.trace import SpanBudget, Stage, TurnPath

DEFAULT_BUDGETS: tuple[SpanBudget, ...] = (
    # Per-stage budgets (p50 targets).
    SpanBudget(
        name="end_of_turn",
        start=Stage.USER_STOPPED,
        end=Stage.TURN_DETECTED,
        budget_ms=300,
    ),
    SpanBudget(name="stt", start=Stage.TURN_DETECTED, end=Stage.STT_FINAL, budget_ms=150),
    SpanBudget(name="router", start=Stage.STT_FINAL, end=Stage.ROUTED, budget_ms=10),
    SpanBudget(
        name="llm_ttft",
        start=Stage.ROUTED,
        end=Stage.LLM_FIRST_TOKEN,
        budget_ms=500,
        paths=frozenset({TurnPath.LLM}),
    ),
    SpanBudget(
        name="tts_first_audio",
        start=Stage.LLM_FIRST_TOKEN,
        end=Stage.TTS_FIRST_AUDIO,
        budget_ms=150,
        paths=frozenset({TurnPath.LLM}),
    ),
    SpanBudget(
        name="tts_first_audio_echo",
        start=Stage.ROUTED,
        end=Stage.TTS_FIRST_AUDIO,
        budget_ms=200,
        paths=frozenset({TurnPath.ECHO}),
    ),
    # End-to-end targets (p95 SLOs).
    SpanBudget(
        name="e2e_fast",
        start=Stage.USER_STOPPED,
        end=Stage.ACTION_STARTED,
        budget_ms=500,
        paths=frozenset({TurnPath.FAST}),
    ),
    SpanBudget(
        name="e2e_llm",
        start=Stage.USER_STOPPED,
        end=Stage.TTS_FIRST_AUDIO,
        budget_ms=1200,
        paths=frozenset({TurnPath.LLM}),
    ),
    SpanBudget(
        name="e2e_echo",
        start=Stage.USER_STOPPED,
        end=Stage.TTS_FIRST_AUDIO,
        budget_ms=700,
        paths=frozenset({TurnPath.ECHO}),
    ),
)

SttBackend = Literal["parakeet", "whisper"]
BargeInMode = Literal["wake_word", "speech", "off"]


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)

    # ---- Audio ----
    # 16 kHz mono int16 is what openWakeWord, Silero VAD and the STT models expect.
    sample_rate: int = 16_000
    # openWakeWord processes 80 ms frames (1280 samples at 16 kHz); everything uses this size.
    frame_ms: int = 80
    earcon: bool = True  # short beep when the wake word is heard
    # Turn Spotify down to this percent of its volume while you talk; 0 or 100 turns it off.
    duck_music_percent: int = Field(default=25, ge=0, le=100)

    # ---- Wake word ----
    # Stand-in until the custom "hey_tommy" model is trained (docs/design/wake-word-training.md).
    wake_model: str = "hey_jarvis_v0.1"
    # Score above which a frame counts as the wake word. Tuned in soak tests.
    wake_threshold: float = Field(default=0.5, ge=0.0, le=1.0)

    # ---- Voice activity / end of turn ----
    vad_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    # Within a turn, speech quieter than the user's loudest frame by more than this is
    # treated as background (TV, other people), not the user. None turns the gate off.
    vad_level_gate_db: float | None = 18.0
    # Save the audio of each turn (what speech-to-text heard) to logs/turn_audio/, so a
    # misheard command can be turned into an eval case with evals/triage.py. Stays on this
    # Mac. On while speech-to-text is tuned to the user's voice.
    save_turn_audio: bool = True
    # Conversation mode: after Tommy replies, keep listening this long for a follow-up
    # without the wake word. Each reply opens a new window. 0 turns it off (only replies
    # ending in a question then listen for an answer).
    followup_window_ms: int = 8000
    # While taking notes, how long a silence between two points may be.
    dictation_window_ms: int = 45_000
    # Wait after Tommy stops talking before listening, so the room's echo of Tommy's
    # own voice isn't taken for the user.
    followup_echo_ms: int = 250
    # How Tommy decides you've finished speaking:
    #   smart:   at each short pause, the Smart Turn model judges from your voice whether
    #            you're done; mid-sentence pauses keep it listening. Then, if the words
    #            end on "from", "and", "the"…, it waits a little longer for the rest.
    #   silence: a fixed silence (end_of_turn_silence_ms) ends the turn.
    turn_detection: Literal["smart", "silence"] = "smart"
    turn_pause_ms: int = 240  # first check after this much silence
    turn_recheck_ms: int = 400  # check again this often while the pause lasts
    turn_max_silence_ms: int = 2000  # end the turn after this much silence regardless
    turn_complete_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    turn_hold_ms: int = 1500  # extra wait when the words sound unfinished
    turn_max_holds: int = 2
    # Silence mode only: silence after speech that ends the turn.
    end_of_turn_silence_ms: int = 400
    # Give up if no speech starts within this time after the wake word.
    no_speech_timeout_ms: int = 5000
    # Hard cap on one utterance.
    max_utterance_ms: int = 15_000

    # ---- Speech-to-text ----
    # whisper: better with accents and names, and takes a list of words to expect (about
    # 1 s a command on an M3). parakeet: about 0.13 s, American English first.
    stt_backend: SttBackend = "whisper"
    parakeet_repo: str = models.PARAKEET_REPO
    whisper_repo: str = models.WHISPER_REPO

    # ---- Text-to-speech ----
    tts_voice: str = "af_heart"  # Kokoro's top-rated voice; the user's pick
    tts_speed: float = Field(default=1.0, gt=0.5, lt=2.0)

    # ---- Barge-in (interrupting Tommy while it speaks) ----
    # wake_word: say "Hey Tommy" to interrupt. Works on laptop speakers.
    # speech:    any speech interrupts. Use with headphones, or Tommy interrupts itself.
    # off:       no interruption.
    barge_in: BargeInMode = "wake_word"
    barge_in_min_speech_ms: int = 240

    # ---- Notes ----
    notes_path: Path = DEFAULT_PATH  # reminders live in the Mac's Reminders app instead

    # ---- On-screen orb ----
    orb: bool = True  # show the animated orb while Tommy listens, thinks and speaks

    # ---- Brain ----
    # local: a model on this Mac via Ollama (free, offline). claude: Claude API (billed).
    # tuned: our own fine-tuned small model, also via Ollama (training/README.md).
    llm_backend: Literal["local", "tuned", "claude"] = "local"
    tuned_model: str = "tommy-1.7b"
    local_model: str = "qwen3.5:4b"
    ollama_host: str = "http://localhost:11434"
    # Claude settings (used when llm_backend is "claude")
    llm_model: str = "claude-opus-5-5"
    # low = short thinking, fastest replies. Raise to medium if answers get worse.
    llm_effort: Literal["low", "medium", "high"] = "low"
    # Fast mode: up to ~2.5x faster output at 2x token price.
    llm_fast_mode: bool = False
    # Forget the conversation after this much quiet (follow-ups like "turn it up" need it).
    conversation_timeout_s: float = 300.0

    budgets: tuple[SpanBudget, ...] = DEFAULT_BUDGETS

    @property
    def frame_samples(self) -> int:
        return self.sample_rate * self.frame_ms // 1000
