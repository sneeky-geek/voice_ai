"""Voice loop state machine, tested with fake models and a fake speaker (no audio hardware)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Callable

import numpy as np
import pytest

from tommy.audio import AudioFrame
from tommy.config import Settings
from tommy.pipeline import State, TurnRecord, VoiceLoop
from tommy.stt import Transcript
from tommy.telemetry.trace import Stage, TurnPath, TurnTrace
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
    speaker: FakeSpeaker, stt: FakeSTT | None = None, ducker: object = None, **settings: object
) -> tuple[VoiceLoop, list[TurnRecord]]:
    turns: list[TurnRecord] = []
    settings.setdefault("followup_window_ms", 0)  # one command per wake word
    loop = VoiceLoop(
        ducker=ducker,  # type: ignore[arg-type]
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


class FakeDucker:
    def __init__(self) -> None:
        self.events: list[str] = []

    def duck(self) -> None:
        self.events.append("down")

    def restore(self) -> None:
        self.events.append("up")


@pytest.mark.asyncio
@pytest.mark.parametrize("speech", [5, 0])  # a command, or a false wake with no speech
async def test_music_is_turned_down_only_while_listening(speech: int) -> None:
    ducker = FakeDucker()
    loop, _ = make_loop(FakeSpeaker(), ducker=ducker, no_speech_timeout_ms=400)
    await feed(loop, [SILENCE, WAKE])
    assert ducker.events == ["down"]
    await feed(loop, [SPEECH] * speech + [SILENCE] * 6, start=2)
    await settle(loop)
    assert loop.state is State.IDLE and ducker.events == ["down", "up"]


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


# ---------------------------------------------------------------- background talk


class RecordingSTT(FakeSTT):
    def __init__(self) -> None:
        super().__init__()
        self.heard: list[AudioFrame] = []

    def transcribe(self, audio: AudioFrame) -> Transcript:
        self.heard.append(audio)
        return super().transcribe(audio)


def voiced(amplitude: int) -> AudioFrame:
    """A speech frame (as the fake VAD sees it) at a given loudness."""
    f = np.full(1280, amplitude, dtype=np.int16)
    f[0] = SPEECH
    return f


@pytest.mark.asyncio
async def test_stt_hears_only_the_user_not_background_talk() -> None:
    stt = RecordingSTT()
    loop, turns = make_loop(FakeSpeaker(), stt=stt)
    loop.process_frame(frame(WAKE), captured_ns=0)
    background, user = voiced(60), voiced(6000)  # about 40 dB apart
    frames = [background] * 6 + [user] * 5 + [frame(SILENCE)] * 6
    for i, f in enumerate(frames, 1):
        loop.process_frame(f, captured_ns=i * 80_000_000)
        await asyncio.sleep(0)
    await settle(loop)
    assert turns and turns[0].outcome == "ok"
    (audio,) = stt.heard
    # 2 frames of lead-in + 5 of the user + 3 after; the rest of the background is cut.
    assert len(audio) == 10 * 1280
    assert int(np.sum(audio[2 * 1280 : 7 * 1280] == 6000)) > 5 * 1270


# ---------------------------------------------------------------- conversation mode


class Clock:
    """Mic timestamps on the real clock (follow-up listening compares against it)."""

    def __init__(self) -> None:
        self.ns = time.perf_counter_ns()

    async def feed(self, loop: VoiceLoop, kinds: list[int]) -> None:
        for kind in kinds:
            self.ns = max(self.ns + 80_000_000, time.perf_counter_ns())
            loop.process_frame(frame(kind), captured_ns=self.ns)
            await asyncio.sleep(0)


def make_chat(
    stt: FakeSTT, playback: list[bool] | None = None, **settings: object
) -> tuple[VoiceLoop, list[TurnRecord]]:
    turns: list[TurnRecord] = []
    played = iter(playback or [])
    loop = VoiceLoop(
        settings=Settings(
            **{"earcon": False, "followup_window_ms": 800, "followup_echo_ms": 0, **settings}
        ),
        wake=FakeWake(),
        vad=FakeVAD(),
        stt=stt,
        tts=FakeTTS(),
        speaker=FakeSpeaker(),
        on_turn=turns.append,
        started_playback=lambda: next(played, False),
    )
    return loop, turns


SAY = [SPEECH] * 5 + [SILENCE] * 6


@pytest.mark.asyncio
async def test_follow_up_needs_no_wake_word() -> None:
    loop, turns = make_chat(ScriptedSTT("open chrome", "and search for cats"))
    clock = Clock()
    await clock.feed(loop, [WAKE, *SAY])
    await until(loop, State.LISTENING)  # still listening after the first reply
    assert turns[0].transcript == "open chrome" and not turns[0].followup
    await clock.feed(loop, SAY)  # no wake word
    await until(loop, State.LISTENING)
    assert turns[1].transcript == "and search for cats" and turns[1].followup
    await clock.feed(loop, [SILENCE] * 12)  # quiet for longer than the window
    await until(loop, State.IDLE)
    assert turns[-1].outcome == "no_speech"


@pytest.mark.asyncio
async def test_saying_thanks_ends_the_conversation() -> None:
    loop, turns = make_chat(ScriptedSTT("open chrome", "thanks tommy"))
    clock = Clock()
    await clock.feed(loop, [WAKE, *SAY])
    await until(loop, State.LISTENING)
    await clock.feed(loop, SAY)
    await until(loop, State.IDLE)
    assert turns[-1].ends_conversation and turns[-1].outcome == "ok"


@pytest.mark.asyncio
async def test_music_starting_ends_the_conversation() -> None:
    loop, _ = make_chat(ScriptedSTT("play coldplay"), playback=[True])
    await Clock().feed(loop, [WAKE, *SAY])
    await until(loop, State.IDLE)


@pytest.mark.asyncio
async def test_filler_or_wake_phrase_in_a_follow_up() -> None:
    loop, turns = make_chat(ScriptedSTT("open chrome", "Hey Jarvis, open notes", "Hmm."))
    clock = Clock()
    await clock.feed(loop, [WAKE, *SAY])
    await until(loop, State.LISTENING)
    await clock.feed(loop, SAY)
    await until(loop, State.LISTENING)
    assert turns[1].transcript == "Open notes"
    await clock.feed(loop, SAY)  # just "hmm": not a request
    await until(loop, State.IDLE)
    assert turns[-1].outcome == "empty_transcript"


@pytest.mark.asyncio
async def test_tommys_own_echo_is_ignored() -> None:
    stt = ScriptedSTT("open chrome", "second")
    loop, turns = make_chat(stt, followup_echo_ms=10_000)  # everything is "echo"
    clock = Clock()
    await clock.feed(loop, [WAKE, *SAY])
    await until(loop, State.LISTENING)
    await clock.feed(loop, SAY)
    assert stt.calls == 1 and len(turns) == 1  # the echo never became a turn


@pytest.mark.asyncio
async def test_conversation_off_goes_back_to_the_wake_word() -> None:
    loop, _ = make_chat(ScriptedSTT("open chrome"), followup_window_ms=0)
    await Clock().feed(loop, [WAKE, *SAY])
    await until(loop, State.IDLE)


# ---------------------------------------------------------------- clicks on the orb


async def eventually(check: Callable[[], bool]) -> None:
    for _ in range(200):
        if check():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out")


async def test_tap_while_speaking_interrupts_and_listens() -> None:
    speaker = FakeSpeaker(hold=True)
    loop, turns = make_loop(speaker)
    await feed(loop, [WAKE, SPEECH, SPEECH, SPEECH, *[SILENCE] * 8])
    await eventually(lambda: bool(speaker.played))
    assert loop.captions == ("play coldplay", "You said: play coldplay")
    loop.tap()
    assert speaker.stopped == 1
    assert loop.state is State.LISTENING
    await eventually(lambda: len(turns) == 1)
    assert turns[0].interrupted


async def test_tap_while_listening_cancels() -> None:
    loop, turns = make_loop(FakeSpeaker())
    await feed(loop, [WAKE, SPEECH])
    loop.tap()
    assert loop.state is State.IDLE
    assert [t.outcome for t in turns] == ["cancelled"]
    assert loop.captions == ("", "")


async def test_tap_while_thinking_cancels_without_replying() -> None:
    speaker = FakeSpeaker()
    loop, turns = make_loop(speaker)
    kinds = [WAKE, SPEECH, SPEECH, SPEECH, *[SILENCE] * 8]
    for i, kind in enumerate(kinds):
        loop.process_frame(frame(kind), captured_ns=i * 80_000_000)
    await asyncio.sleep(0)
    assert str(loop.state) == "thinking"
    loop.tap()
    assert str(loop.state) == "idle"
    await eventually(lambda: len(turns) == 1)
    assert turns[0].outcome == "cancelled" and not speaker.played


async def test_tap_when_idle_does_nothing() -> None:
    loop, turns = make_loop(FakeSpeaker())
    loop.tap()
    assert loop.state is State.IDLE and not turns


async def test_saying_nothing_back_keeps_the_conversation_open() -> None:
    async def quiet(text: str, trace: TurnTrace) -> AsyncIterator[str]:
        trace.mark(Stage.ROUTED)
        return
        yield ""

    speaker = QuietSpeaker()
    loop, turns = make_loop(speaker, followup_window_ms=8000)
    loop._responder = quiet
    await feed(loop, [WAKE, SPEECH, SPEECH, SPEECH, *[SILENCE] * 8])
    await eventually(lambda: len(turns) == 1)
    assert not speaker.played
    assert str(loop.state) == "listening"


class QuietSpeaker(FakeSpeaker):
    """Like the real one: waiting returns at once when nothing was played."""

    async def wait_until_done(self) -> None:
        if self.played:
            await super().wait_until_done()
