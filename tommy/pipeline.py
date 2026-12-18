"""The voice loop: wake word -> listen -> transcribe -> respond -> speak, with barge-in.

State machine (one mic frame = 80 ms):

    IDLE ──wake word──► LISTENING ──end of turn──► THINKING ──transcript──► SPEAKING
      ▲                    │ no speech                │ empty                  │ done
      └────────────────────┴──────────────────────────┴────────────────────────┘
                           ▲                                                  │
                           └──────────────── barge-in ◄───────────────────────┘

The frame loop never blocks: transcription and speech run in a background task,
heavy model calls run in worker threads. Every turn produces a TurnTrace.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

import numpy as np

from tommy.audio import AudioFrame
from tommy.audio.io import AudioOutput, TimedFrame, beep
from tommy.config import Settings
from tommy.conversation import is_filler, says_goodbye, strip_wake_phrase
from tommy.stt import SpeechToText
from tommy.telemetry.trace import Stage, TurnPath, TurnTrace
from tommy.tts import TextToSpeech
from tommy.vad import VoiceActivityDetector
from tommy.vad.endpointer import Endpointer, EndpointKind
from tommy.vad.level_gate import LevelGate, frame_db, speech_span
from tommy.vad.turn_text import sounds_unfinished
from tommy.wakeword import WakeWordDetector

log = logging.getLogger(__name__)

# Turns a transcript into spoken text. It sets trace.path and marks ROUTED (and
# ACTION_STARTED / LLM_FIRST_TOKEN when they happen). Phase 2: tommy.brain.Brain.respond.
Responder = Callable[[str, TurnTrace], AsyncIterator[str]]


async def echo_responder(text: str, trace: TurnTrace) -> AsyncIterator[str]:
    """Phase 1 'brain': repeat what was heard (``tommy --echo``)."""
    trace.path = TurnPath.ECHO
    trace.mark(Stage.ROUTED)
    yield f"You said: {text}"


async def _once(text: str) -> AsyncIterator[str]:
    yield text


SILENT_DB = -120.0


class State(StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"


@dataclass
class TurnRecord:
    trace: TurnTrace
    transcript: str = ""
    response: str = ""
    interrupted: bool = False
    outcome: str = "ok"  # ok | no_speech | empty_transcript | cancelled | error
    holds: int = 0  # times Tommy waited because the words sounded unfinished
    resumed: bool = False  # this response task handed the turn back to listening
    audio: AudioFrame | None = field(default=None, repr=False)  # what STT last heard
    followup: bool = False  # heard in conversation mode, without the wake word
    ends_conversation: bool = False  # the user said they're done ("thanks", "bye")


class Ducker(Protocol):
    def duck(self) -> None: ...
    def restore(self) -> None: ...


class TurnModel(Protocol):
    def complete_probability(self, audio: AudioFrame) -> float: ...


class VoiceLoop:
    def __init__(
        self,
        *,
        settings: Settings,
        wake: WakeWordDetector,
        vad: VoiceActivityDetector,
        stt: SpeechToText,
        tts: TextToSpeech,
        speaker: AudioOutput,
        responder: Responder = echo_responder,
        turn_model: TurnModel | None = None,
        on_turn: Callable[[TurnRecord], None] | None = None,
        started_playback: Callable[[], bool] | None = None,
        dictating: Callable[[], bool] | None = None,
        ducker: Ducker | None = None,
    ) -> None:
        self._s = settings
        self._wake = wake
        self._vad = vad
        self._stt = stt
        self._tts = tts
        self._speaker = speaker
        self._responder = responder
        self._on_turn = on_turn or (lambda record: None)
        # Did the last turn start music or a video? Then stop listening for follow-ups.
        self._started_playback = started_playback or (lambda: False)
        # Is the user dictating notes? Then give them longer to think between sentences.
        self._dictating = dictating or (lambda: False)
        # Turns the music down while the user talks (tommy/ducking.py).
        self._ducker = ducker
        self._listen_from_ns = 0  # ignore mic frames before this (Tommy's own echo)
        self._turn_model = turn_model if settings.turn_detection == "smart" else None
        self._gate = LevelGate(settings.vad_level_gate_db, settings.vad_threshold)

        self._endpointer = Endpointer(
            frame_ms=settings.frame_ms,
            threshold=settings.vad_threshold,
            silence_ms=settings.end_of_turn_silence_ms,
            no_speech_timeout_ms=settings.no_speech_timeout_ms,
            max_utterance_ms=settings.max_utterance_ms,
            turn_complete=self._turn_probability if self._turn_model else None,
            complete_threshold=settings.turn_complete_threshold,
            pause_ms=settings.turn_pause_ms,
            recheck_ms=settings.turn_recheck_ms,
            max_silence_ms=settings.turn_max_silence_ms,
        )
        # Detects the start of speech while Tommy talks ("speech" barge-in mode).
        self._barge = Endpointer(
            frame_ms=settings.frame_ms,
            threshold=settings.vad_threshold,
            min_speech_ms=settings.barge_in_min_speech_ms,
            no_speech_timeout_ms=10**9,
        )
        self._recent: deque[tuple[AudioFrame, float, int]] = deque(
            maxlen=max(1, settings.barge_in_min_speech_ms // settings.frame_ms + 2)
        )
        self._earcon = beep(speaker.sample_rate) if settings.earcon else None

        self.state = State.IDLE
        self._buffer: list[AudioFrame] = []
        # Per buffered frame: loudness (dBFS) and raw VAD probability, to trim the clip.
        self._levels: list[float] = []
        self._raw: list[float] = []
        # While a finished-sounding turn is being transcribed, keep listening in case the
        # words turn out unfinished and the user carries on: (speech prob, capture time).
        self._deciding = False
        self._held: list[tuple[float, int]] = []
        self._last_text = ""  # transcript of the turn audio before a hold
        self.mic_db = SILENT_DB  # loudness of the latest listening frame
        self._announcing = ""
        self._record: TurnRecord | None = None
        self._task: asyncio.Task[None] | None = None
        self._announcements: set[asyncio.Task[None]] = set()

    # ------------------------------------------------------------------ frame loop

    async def run(self, frames: AsyncIterator[TimedFrame]) -> None:
        try:
            async for frame, captured_ns in frames:
                self.process_frame(frame, captured_ns)
        finally:
            if self._task:
                self._task.cancel()

    def process_frame(self, frame: AudioFrame, captured_ns: int) -> None:
        if self.state is State.IDLE:
            if self._wake.process(frame):
                self._start_listening(captured_ns)
        elif self.state is State.LISTENING:
            self._listen(frame, captured_ns)
        elif self.state is State.SPEAKING:
            self._check_barge_in(frame, captured_ns)
        elif self._deciding:  # THINKING, but the user may still be mid-sentence
            self._held.append((self._observe(frame), captured_ns))

    # ------------------------------------------------------------------ listening

    def _start_listening(
        self,
        captured_ns: int,
        replay: list[tuple[AudioFrame, float, int]] | None = None,
        *,
        followup: bool = False,
    ) -> None:
        self._wake.reset()
        self._vad.reset()
        window = self._s.followup_window_ms or self._s.no_speech_timeout_ms
        if self._dictating():
            window = self._s.dictation_window_ms
        self._endpointer.reset(no_speech_timeout_ms=window if followup else None)
        self._gate.reset()
        self._listen_from_ns = captured_ns + self._s.followup_echo_ms * 1_000_000 if followup else 0
        trace = TurnTrace()
        trace.mark(Stage.WAKE_DETECTED, at_ns=captured_ns)
        self._record = TurnRecord(trace=trace, followup=followup)
        self._clear_buffer()
        self._deciding = False
        self._held = []
        self._last_text = ""
        self.mic_db = SILENT_DB
        self.state = State.LISTENING
        if self._ducker is not None:
            self._ducker.duck()
        if self._earcon is not None and not replay and not followup:
            self._speaker.play(self._earcon)
        log.info("still listening… (say \"thanks\" or just stop talking to end)"
                 if followup else "listening…")  # fmt: skip
        # Barge-in by speech: the user is already talking, so feed those frames in first.
        for frame, prob, ns in replay or []:
            self._endpointer.update(self._observe(frame, prob), ns)

    def _listen(self, frame: AudioFrame, captured_ns: int) -> None:
        assert self._record is not None
        if captured_ns < self._listen_from_ns:
            return  # still the echo of Tommy's own voice
        self._on_vad(self._observe(frame), captured_ns)

    def _observe(self, frame: AudioFrame, prob: float | None = None) -> float:
        """Buffer a turn frame; return its VAD probability, ignoring speech too quiet to
        be the user (background talk)."""
        raw = self._vad.speech_prob(frame) if prob is None else prob
        level = self.mic_db = frame_db(frame)
        self._buffer.append(frame)
        self._levels.append(level)
        self._raw.append(raw)
        return self._gate.gate(frame, raw, level)

    def _clear_buffer(self) -> None:
        self._buffer, self._levels, self._raw = [], [], []

    def _speech_audio(self) -> AudioFrame:
        """The turn audio trimmed to the user's own speech (judged against the turn's
        loudest frame), so background talk before or after doesn't reach STT."""
        start, end = speech_span(self._levels, self._raw,
                                 range_db=self._s.vad_level_gate_db,
                                 threshold=self._s.vad_threshold)  # fmt: skip
        return np.concatenate(self._buffer[start:end] or self._buffer)

    def _on_vad(self, prob: float, captured_ns: int) -> None:
        assert self._record is not None
        event = self._endpointer.update(prob, captured_ns)
        if event is None or event.kind is EndpointKind.SPEECH_STARTED:
            return
        if event.kind is EndpointKind.NO_SPEECH:
            if self._record.followup:
                log.info("conversation over: say the wake word to talk again")
            self._record.outcome = "no_speech"
            self._finish_turn(self._record)
            return

        trace = self._record.trace
        trace.mark(Stage.USER_STOPPED, at_ns=event.last_speech_ns)
        trace.mark(Stage.TURN_DETECTED)
        p = self._endpointer.last_complete_prob
        log.debug("turn ended (%s%s)", self._endpointer.end_reason,
                  f", smart turn {p:.2f}" if p is not None else "")  # fmt: skip
        audio = self._speech_audio()
        self._record.audio = audio
        self.state = State.THINKING
        self._deciding = not event.truncated
        self._held = []
        self._task = asyncio.create_task(self._respond(audio, self._record))

    def _turn_probability(self) -> float:
        """Smart Turn's verdict on everything said so far in this turn."""
        assert self._turn_model is not None
        return self._turn_model.complete_probability(np.concatenate(self._buffer))

    def _wait_for_more(self, text: str, record: TurnRecord) -> bool:
        return (
            self._deciding
            and self._turn_model is not None
            and record.holds < self._s.turn_max_holds
            and self._endpointer.end_reason != "hold_timeout"
            and sounds_unfinished(text)
        )

    def _resume_listening(self, record: TurnRecord) -> None:
        """The words sounded unfinished: keep listening for the rest of the sentence."""
        record.holds += 1
        record.resumed = True
        log.info("waiting for the rest of: %s", record.transcript)
        self.state = State.LISTENING
        self._deciding = False
        self._endpointer.hold(self._s.turn_hold_ms)
        held, self._held = self._held, []
        for prob, ns in held:  # what the user said while Tommy was transcribing
            if self.state is not State.LISTENING:
                break
            self._on_vad(prob, ns)

    # ------------------------------------------------------------------ responding

    async def _respond(self, audio: AudioFrame, record: TurnRecord) -> None:
        trace = record.trace
        record.resumed = False
        try:
            if self._endpointer.end_reason == "hold_timeout" and self._last_text:
                text = self._last_text  # user stayed quiet: same words as before
            else:
                text = (await asyncio.to_thread(self._stt.transcribe, audio)).text
            trace.mark(Stage.STT_FINAL)
            record.transcript = text
            if text and self._wait_for_more(text, record):
                self._last_text = text
                self._resume_listening(record)
                return
            self._deciding = False
            self._clear_buffer()
            self._held = []
            if record.followup:
                text = strip_wake_phrase(text)
                if is_filler(text):
                    text = ""  # an "um" or a noise: not a request
                record.transcript = text
            record.ends_conversation = says_goodbye(text)
            if not text:
                record.outcome = "empty_transcript"
                return
            log.info("heard: %s", text)

            self._speaker.take_first_played_ns()  # ignore the earcon's timing
            self._enter_speaking()

            async for audio_chunk in self._tts.synthesize(self._collect(record)):
                self._speaker.play(audio_chunk)
            await self._speaker.wait_until_done()
        except asyncio.CancelledError:
            record.interrupted = True
            raise
        except Exception:
            record.outcome = "error"
            log.exception("turn failed")
        finally:
            first_audio = self._speaker.take_first_played_ns()
            if first_audio is not None:
                trace.mark(Stage.TTS_FIRST_AUDIO, at_ns=first_audio)
            # If a barge-in already started a new turn, it owns the state now.
            if record.resumed:
                if self._task is asyncio.current_task():
                    self._task = None  # listening again; this turn isn't over
            elif self._task is asyncio.current_task():
                self._task = None
                if self._keep_listening(record):
                    # Conversation mode: listen for a follow-up without the wake word.
                    self._on_turn(record)
                    self._start_listening(time.perf_counter_ns(), followup=True)
                else:
                    self._finish_turn(record)
            else:
                self._started_playback()  # forget this turn's actions
                self._on_turn(record)

    def _keep_listening(self, record: TurnRecord) -> bool:
        """After a reply: keep the conversation going, or go back to the wake word?"""
        playing = self._started_playback()  # music would be heard as the user
        if record.outcome != "ok" or record.ends_conversation or playing:
            return False
        asked = record.response.rstrip().endswith("?")
        return asked or self._dictating() or self._s.followup_window_ms > 0

    async def _collect(self, record: TurnRecord) -> AsyncIterator[str]:
        async for chunk in self._responder(record.transcript, record.trace):
            record.response += chunk
            yield chunk

    def _enter_speaking(self) -> None:
        self._wake.reset()
        self._vad.reset()
        self._barge.reset()
        self._recent.clear()
        self.state = State.SPEAKING

    # ------------------------------------------------------------------ barge-in

    def _check_barge_in(self, frame: AudioFrame, captured_ns: int) -> None:
        mode = self._s.barge_in
        if mode == "wake_word":
            if self._wake.process(frame):
                self._interrupt(captured_ns)
        elif mode == "speech":
            prob = self._vad.speech_prob(frame)
            self._recent.append((frame, prob, captured_ns))
            event = self._barge.update(prob, captured_ns)
            if event and event.kind is EndpointKind.SPEECH_STARTED:
                self._interrupt(captured_ns, replay=list(self._recent))

    def _interrupt(
        self, captured_ns: int, replay: list[tuple[AudioFrame, float, int]] | None = None
    ) -> None:
        log.info("barge-in: stopping speech")
        for announcement in list(self._announcements):
            announcement.cancel()
        self._speaker.stop_now()
        task, self._task = self._task, None
        if task:
            task.cancel()
        self._start_listening(captured_ns, replay=replay)

    def tap(self) -> None:
        """The on-screen orb was clicked: cut in while Tommy talks, otherwise cancel."""
        if self.state is State.SPEAKING:
            self._interrupt(time.perf_counter_ns())
        elif self.state in (State.LISTENING, State.THINKING) and self._record is not None:
            log.info("cancelled")
            record, task = self._record, self._task
            self._task = None
            self._deciding = False
            record.outcome = "cancelled"
            if task is None:
                self._finish_turn(record)
                return
            task.cancel()  # its cleanup logs the turn
            self.state = State.IDLE
            self._record = None
            self._wake.reset()
            if self._ducker is not None:
                self._ducker.restore()

    @property
    def captions(self) -> tuple[str, str]:
        """(what the user said, what Tommy is saying) right now."""
        if self._announcing:
            return "", self._announcing
        record = self._record
        return (record.transcript, record.response) if record else ("", "")

    # ------------------------------------------------------------------ announcements

    def announce(self, text: str) -> None:
        """Say something unprompted (e.g. a timer finished) once Tommy is idle."""
        task = asyncio.get_running_loop().create_task(self._announce(text))
        self._announcements.add(task)
        task.add_done_callback(self._announcements.discard)

    def _current_state(self) -> State:
        return self.state  # a call, so mypy doesn't narrow self.state across awaits

    async def _announce(self, text: str) -> None:
        while self.state is not State.IDLE:
            await asyncio.sleep(0.1)
        self._announcing = text
        self._enter_speaking()
        try:
            async for chunk in self._tts.synthesize(_once(text)):
                self._speaker.play(chunk)
            await self._speaker.wait_until_done()
        finally:
            self._announcing = ""
            if self._current_state() is State.SPEAKING and self._task is None:
                self.state = State.IDLE
                self._wake.reset()

    # ------------------------------------------------------------------ bookkeeping

    def _finish_turn(self, record: TurnRecord) -> None:
        self.state = State.IDLE
        self._record = None
        self._wake.reset()
        if self._ducker is not None:
            self._ducker.restore()
        self._on_turn(record)
