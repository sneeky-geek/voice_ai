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
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

import numpy as np

from tommy.audio import AudioFrame
from tommy.audio.io import AudioOutput, TimedFrame, beep
from tommy.config import Settings
from tommy.stt import SpeechToText
from tommy.telemetry.trace import Stage, TurnPath, TurnTrace
from tommy.tts import TextToSpeech
from tommy.vad import VoiceActivityDetector
from tommy.vad.endpointer import Endpointer, EndpointKind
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
    outcome: str = "ok"  # ok | no_speech | empty_transcript | error
    holds: int = 0  # times Tommy waited because the words sounded unfinished
    resumed: bool = False  # this response task handed the turn back to listening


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
    ) -> None:
        self._s = settings
        self._wake = wake
        self._vad = vad
        self._stt = stt
        self._tts = tts
        self._speaker = speaker
        self._responder = responder
        self._on_turn = on_turn or (lambda record: None)
        self._turn_model = turn_model if settings.turn_detection == "smart" else None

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
        # While a finished-sounding turn is being transcribed, keep listening in case the
        # words turn out unfinished and the user carries on: (speech prob, capture time).
        self._deciding = False
        self._held: list[tuple[float, int]] = []
        self._last_text = ""  # transcript of the turn audio before a hold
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
            self._buffer.append(frame)
            self._held.append((self._vad.speech_prob(frame), captured_ns))

    # ------------------------------------------------------------------ listening

    def _start_listening(
        self, captured_ns: int, replay: list[tuple[AudioFrame, float, int]] | None = None
    ) -> None:
        self._wake.reset()
        self._vad.reset()
        self._endpointer.reset()
        trace = TurnTrace()
        trace.mark(Stage.WAKE_DETECTED, at_ns=captured_ns)
        self._record = TurnRecord(trace=trace)
        self._buffer = []
        self._deciding = False
        self._held = []
        self._last_text = ""
        self.state = State.LISTENING
        if self._earcon is not None and not replay:
            self._speaker.play(self._earcon)
        log.info("listening…")
        # Barge-in by speech: the user is already talking, so feed those frames in first.
        for frame, prob, ns in replay or []:
            self._buffer.append(frame)
            self._endpointer.update(prob, ns)

    def _listen(self, frame: AudioFrame, captured_ns: int) -> None:
        assert self._record is not None
        self._buffer.append(frame)
        self._on_vad(self._vad.speech_prob(frame), captured_ns)

    def _on_vad(self, prob: float, captured_ns: int) -> None:
        assert self._record is not None
        event = self._endpointer.update(prob, captured_ns)
        if event is None or event.kind is EndpointKind.SPEECH_STARTED:
            return
        if event.kind is EndpointKind.NO_SPEECH:
            self._record.outcome = "no_speech"
            self._finish_turn(self._record)
            return

        trace = self._record.trace
        trace.mark(Stage.USER_STOPPED, at_ns=event.last_speech_ns)
        trace.mark(Stage.TURN_DETECTED)
        p = self._endpointer.last_complete_prob
        log.debug("turn ended (%s%s)", self._endpointer.end_reason,
                  f", smart turn {p:.2f}" if p is not None else "")  # fmt: skip
        audio = np.concatenate(self._buffer)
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
            self._buffer = []
            self._held = []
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
                if self._expects_reply(record):
                    # Tommy asked a question: listen for the answer without the wake word.
                    self._on_turn(record)
                    self._start_listening(time.perf_counter_ns())
                else:
                    self._finish_turn(record)
            else:
                self._on_turn(record)

    @staticmethod
    def _expects_reply(record: TurnRecord) -> bool:
        return record.outcome == "ok" and record.response.rstrip().endswith("?")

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
        self._enter_speaking()
        try:
            async for chunk in self._tts.synthesize(_once(text)):
                self._speaker.play(chunk)
            await self._speaker.wait_until_done()
        finally:
            if self._current_state() is State.SPEAKING and self._task is None:
                self.state = State.IDLE
                self._wake.reset()

    # ------------------------------------------------------------------ bookkeeping

    def _finish_turn(self, record: TurnRecord) -> None:
        self.state = State.IDLE
        self._record = None
        self._wake.reset()
        self._on_turn(record)
