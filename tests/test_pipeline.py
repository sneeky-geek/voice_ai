"""Voice loop state machine, tested with fake models and a fake speaker (no audio hardware)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import numpy as np
import pytest

from tommy.audio import AudioFrame
from tommy.config import Settings
from tommy.pipeline import State, TurnRecord, VoiceLoop
from tommy.stt import Transcript
from tommy.telemetry.trace import Stage, TurnPath
from tommy.wakeword import WakeEvent

# Frame "content" is encoded in the first sample so fakes know what they're hearing.
WAKE, SPEECH, SILENCE = 1, 2, 0


def frame(kind: int) -> AudioFrame:
    f = np.zeros(1280, dtype=np.int16)
    f[0] = kind
    return f


class FakeWake:
    def process(self, f: AudioFrame) -> WakeEvent | None:
        return WakeEvent("hey_tommy", 0.9, 0) if f[0] == WAKE else None

    def reset(self) -> None:
        pass


class FakeVAD:
    def speech_prob(self, f: AudioFrame) -> float:
        return 0.9 if f[0] in (SPEECH, WAKE) else 0.0

    def reset(self) -> None:
        pass


class FakeSTT:
    name = "fake"

    def __init__(self, text: str = "play coldplay") -> None:
        self.text = text

    def transcribe(self, audio: AudioFrame) -> Transcript:
        return Transcript(self.text)

    def warm_up(self) -> None:
        pass


class FakeTTS:
    sample_rate = 24_000

    async def synthesize(self, text: AsyncIterator[str]) -> AsyncIterator[AudioFrame]:
        async for _ in text:
            yield np.ones(2400, dtype=np.int16)

    def warm_up(self) -> None:
        pass


class FakeSpeaker:
    sample_rate = 24_000

    def __init__(self, hold: bool = False) -> None:
        self.played: list[AudioFrame] = []
        self.stopped = 0
        self.hold = hold  # keep "playing" until stop_now (to test barge-in)
        self._done = asyncio.Event()
        self._first: int | None = None

    def play(self, audio: AudioFrame) -> None:
        self.played.append(audio)
        self._first = self._first or 123
        if not self.hold:
            self._done.set()

    def stop_now(self) -> None:
        self.stopped += 1
        self._done.set()

    def take_first_played_ns(self) -> int | None:
        ts, self._first = self._first, None
        return ts

    async def wait_until_done(self) -> None:
        await self._done.wait()
        self._done = asyncio.Event()


def make_loop(
    speaker: FakeSpeaker, stt: FakeSTT | None = None, **settings: object
) -> tuple[VoiceLoop, list[TurnRecord]]:
    turns: list[TurnRecord] = []
    loop = VoiceLoop(
        settings=Settings(earcon=False, **settings),
        wake=FakeWake(),
        vad=FakeVAD(),
        stt=stt or FakeSTT(),
        tts=FakeTTS(),
        speaker=speaker,
        on_turn=turns.append,
    )
    return loop, turns


async def feed(loop: VoiceLoop, kinds: list[int], start: int = 0) -> None:
    for i, kind in enumerate(kinds, start):
        loop.process_frame(frame(kind), captured_ns=i * 80_000_000)
        await asyncio.sleep(0)  # let the background task make progress


def state_of(loop: VoiceLoop) -> State:
    """Read state through a call so mypy doesn't narrow it across awaits."""
    return loop.state


async def settle(loop: VoiceLoop) -> None:
    for _ in range(50):
        if loop.state is State.IDLE:
            return
        await asyncio.sleep(0.01)


@pytest.mark.asyncio
async def test_full_turn_echoes_transcript() -> None:
    speaker = FakeSpeaker()
    loop, turns = make_loop(speaker)
    await feed(loop, [SILENCE, WAKE] + [SPEECH] * 5 + [SILENCE] * 5)
    await settle(loop)

    assert loop.state is State.IDLE
    [turn] = turns
    assert turn.outcome == "ok"
    assert turn.transcript == "play coldplay"
    assert turn.response == "You said: play coldplay"
    assert turn.trace.path is TurnPath.ECHO
    for stage in (Stage.WAKE_DETECTED, Stage.USER_STOPPED, Stage.STT_FINAL, Stage.ROUTED):
        assert stage in turn.trace.marks_ns
    assert len(speaker.played) == 1


@pytest.mark.asyncio
async def test_no_speech_after_wake_returns_to_idle() -> None:
    loop, turns = make_loop(FakeSpeaker(), no_speech_timeout_ms=400)
    await feed(loop, [WAKE] + [SILENCE] * 6)
    assert loop.state is State.IDLE
    assert turns[0].outcome == "no_speech"


@pytest.mark.asyncio
async def test_empty_transcript_is_not_spoken() -> None:
    speaker = FakeSpeaker()
    loop, turns = make_loop(speaker, stt=FakeSTT(text=""))
    await feed(loop, [WAKE] + [SPEECH] * 3 + [SILENCE] * 5)
    await settle(loop)
    assert turns[0].outcome == "empty_transcript"
    assert speaker.played == []


@pytest.mark.asyncio
async def test_wake_word_barge_in_interrupts_and_listens_again() -> None:
    speaker = FakeSpeaker(hold=True)
    loop, turns = make_loop(speaker, barge_in="wake_word")
    await feed(loop, [WAKE] + [SPEECH] * 3 + [SILENCE] * 5)
    for _ in range(20):
        await asyncio.sleep(0)
    assert loop.state is State.SPEAKING

    await feed(loop, [SILENCE, WAKE], start=100)
    await asyncio.sleep(0.01)
    assert speaker.stopped == 1
    assert state_of(loop) is State.LISTENING
    assert turns[0].interrupted


@pytest.mark.asyncio
async def test_speech_barge_in() -> None:
    speaker = FakeSpeaker(hold=True)
    loop, _ = make_loop(speaker, barge_in="speech")
    await feed(loop, [WAKE] + [SPEECH] * 3 + [SILENCE] * 5)
    for _ in range(20):
        await asyncio.sleep(0)
    assert loop.state is State.SPEAKING

    await feed(loop, [SPEECH] * 3, start=100)
    await asyncio.sleep(0.01)
    assert speaker.stopped == 1
    assert state_of(loop) is State.LISTENING


@pytest.mark.asyncio
async def test_barge_in_off_ignores_wake_word_while_speaking() -> None:
    speaker = FakeSpeaker(hold=True)
    loop, _ = make_loop(speaker, barge_in="off")
    await feed(loop, [WAKE] + [SPEECH] * 3 + [SILENCE] * 5)
    for _ in range(20):
        await asyncio.sleep(0)
    await feed(loop, [WAKE], start=100)
    assert speaker.stopped == 0
    assert loop.state is State.SPEAKING


# ---------------------------------------------------------------- smart turn-taking


class FakeTurnModel:
    def __init__(self, prob: float) -> None:
        self.prob = prob
        self.calls = 0

    def complete_probability(self, audio: AudioFrame) -> float:
        self.calls += 1
        return self.prob


class ScriptedSTT(FakeSTT):
    """Returns the given transcripts in order (the last one repeats)."""

    def __init__(self, *texts: str) -> None:
        super().__init__(texts[0])
        self.texts = list(texts)
        self.calls = 0

    def transcribe(self, audio: AudioFrame) -> Transcript:
        self.calls += 1
        return Transcript(self.texts[min(self.calls - 1, len(self.texts) - 1)])


def make_smart(
    speaker: FakeSpeaker, stt: FakeSTT, model: FakeTurnModel
) -> tuple[VoiceLoop, list[TurnRecord]]:
    turns: list[TurnRecord] = []
    loop = VoiceLoop(
        settings=Settings(earcon=False),
        wake=FakeWake(),
        vad=FakeVAD(),
        stt=stt,
        tts=FakeTTS(),
        speaker=speaker,
        turn_model=model,
        on_turn=turns.append,
    )
    return loop, turns


async def until(loop: VoiceLoop, state: State) -> None:
    for _ in range(200):
        if loop.state is state:
            return
        await asyncio.sleep(0.005)
    raise AssertionError(f"never reached {state}, stuck in {loop.state}")


@pytest.mark.asyncio
async def test_finished_sentence_ends_turn_at_short_pause() -> None:
    model = FakeTurnModel(0.95)
    loop, turns = make_smart(FakeSpeaker(), FakeSTT(), model)
    await feed(loop, [WAKE] + [SPEECH] * 5 + [SILENCE] * 3)  # 240 ms pause
    assert state_of(loop) is not State.LISTENING
    assert model.calls == 1
    await settle(loop)
    assert turns[0].transcript == "play coldplay"


@pytest.mark.asyncio
async def test_mid_sentence_pause_keeps_listening() -> None:
    loop, _ = make_smart(FakeSpeaker(), FakeSTT(), FakeTurnModel(0.1))
    await feed(loop, [WAKE] + [SPEECH] * 5 + [SILENCE] * 6)  # 480 ms, model says "not done"
    assert state_of(loop) is State.LISTENING


@pytest.mark.asyncio
async def test_unfinished_words_wait_for_the_rest() -> None:
    stt = ScriptedSTT("Play the song from", "Play the song from Interstellar.")
    loop, turns = make_smart(FakeSpeaker(), stt, FakeTurnModel(0.95))
    await feed(loop, [WAKE] + [SPEECH] * 5 + [SILENCE] * 3)
    await until(loop, State.LISTENING)  # transcript ended on "from": listen again
    assert turns == []
    await feed(loop, [SPEECH] * 4 + [SILENCE] * 3, start=20)
    await settle(loop)
    assert [t.transcript for t in turns] == ["Play the song from Interstellar."]
    assert turns[0].holds == 1 and stt.calls == 2


@pytest.mark.asyncio
async def test_unfinished_words_then_silence_uses_what_was_said() -> None:
    stt = ScriptedSTT("Play the song from")
    loop, turns = make_smart(FakeSpeaker(), stt, FakeTurnModel(0.95))
    await feed(loop, [WAKE] + [SPEECH] * 5 + [SILENCE] * 3)
    await until(loop, State.LISTENING)
    await feed(loop, [SILENCE] * 20, start=20)  # hold is 1500 ms = 19 frames
    await settle(loop)
    assert [t.transcript for t in turns] == ["Play the song from"]
    assert stt.calls == 1  # the quiet hold didn't re-transcribe
