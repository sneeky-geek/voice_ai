from typing import Any

from tommy.vad.endpointer import Endpointer, EndpointEvent, EndpointKind

FRAME_MS = 80
SPEECH, SILENCE = 0.9, 0.1


def feed(ep: Endpointer, probs: list[float]) -> list[tuple[int, EndpointEvent]]:
    """Feed one prob per frame; frame i is captured at i * 80 ms. Returns (frame, event)."""
    events = []
    for i, p in enumerate(probs):
        ev = ep.update(p, frame_ns=i * FRAME_MS * 1_000_000)
        if ev:
            events.append((i, ev))
    return events


def make(**kw: Any) -> Endpointer:
    return Endpointer(frame_ms=FRAME_MS, min_speech_ms=160, silence_ms=400, **kw)


def test_speech_then_silence_ends_turn() -> None:
    # 2 frames to start speech, 10 speech frames, then 5 silent frames (= 400 ms)
    events = feed(make(), [SPEECH] * 10 + [SILENCE] * 5)
    kinds = [ev.kind for _, ev in events]
    assert kinds == [EndpointKind.SPEECH_STARTED, EndpointKind.TURN_ENDED]
    frame, end = events[-1]
    assert frame == 14
    # Latency is measured from the last speech frame, not from when silence was confirmed.
    assert end.last_speech_ns == 9 * FRAME_MS * 1_000_000


def test_short_pause_does_not_end_turn() -> None:
    events = feed(make(), [SPEECH] * 5 + [SILENCE] * 3 + [SPEECH] * 5)
    assert [ev.kind for _, ev in events] == [EndpointKind.SPEECH_STARTED]


def test_single_noise_blip_is_not_speech() -> None:
    events = feed(make(no_speech_timeout_ms=800), [SPEECH] + [SILENCE] * 9)
    assert [ev.kind for _, ev in events] == [EndpointKind.NO_SPEECH]


def test_max_utterance_truncates() -> None:
    events = feed(make(max_utterance_ms=800), [SPEECH] * 20)
    frame, ev = events[1]  # first event after SPEECH_STARTED
    assert ev.kind is EndpointKind.TURN_ENDED and ev.truncated
    assert frame == 9


def test_reset_starts_fresh() -> None:
    ep = make()
    feed(ep, [SPEECH] * 5)
    assert ep.in_speech
    ep.reset()
    assert not ep.in_speech


# ---------------------------------------------------------------- smart turn mode


def first_end(events: list[tuple[int, EndpointEvent]]) -> int | None:
    return next((i for i, ev in events if ev.kind is EndpointKind.TURN_ENDED), None)


def smart(answers: list[float]) -> tuple[Endpointer, list[int]]:
    """Endpointer whose model returns `answers` in order; records when it was asked."""
    asked: list[int] = []

    def turn_complete() -> float:
        asked.append(len(asked))
        return answers[min(len(asked) - 1, len(answers) - 1)]

    ep = Endpointer(
        frame_ms=FRAME_MS, min_speech_ms=160, turn_complete=turn_complete,
        pause_ms=240, recheck_ms=400, max_silence_ms=2000,
    )  # fmt: skip
    return ep, asked


def test_finished_sentence_ends_at_first_short_pause() -> None:
    ep, asked = smart([0.95])
    events = feed(ep, [SPEECH] * 10 + [SILENCE] * 3)  # 240 ms pause
    assert [ev.kind for _, ev in events][-1] is EndpointKind.TURN_ENDED
    assert events[-1][0] == 12 and len(asked) == 1


def test_mid_sentence_pause_keeps_listening_and_rechecks() -> None:
    ep, asked = smart([0.1, 0.2, 0.9])
    events = feed(ep, [SPEECH] * 10 + [SILENCE] * 15)
    # asked at 240 ms (frame 12), 640 ms (17), 1040 ms (22) -> ends on the third answer
    assert first_end(events) == 22 and len(asked) == 3


def test_user_carries_on_after_pause() -> None:
    ep, _ = smart([0.1])
    events = feed(ep, [SPEECH] * 10 + [SILENCE] * 4 + [SPEECH] * 6)
    assert [ev.kind for _, ev in events] == [EndpointKind.SPEECH_STARTED]


def test_long_silence_ends_turn_even_if_model_says_unfinished() -> None:
    ep, _ = smart([0.0])
    events = feed(ep, [SPEECH] * 10 + [SILENCE] * 30)
    assert first_end(events) == 10 + 25 - 1  # 2000 ms = 25 frames of silence


def test_hold_waits_for_more_then_gives_up() -> None:
    ep, _ = smart([0.95])
    feed(ep, [SPEECH] * 10 + [SILENCE] * 3)
    ep.hold(800)  # 10 frames
    events = feed(ep, [SILENCE] * 12)
    assert first_end(events) == 9


def test_hold_then_user_continues_uses_normal_turn_end() -> None:
    ep, asked = smart([0.95])
    feed(ep, [SPEECH] * 10 + [SILENCE] * 3)
    ep.hold(800)
    events = feed(ep, [SILENCE] * 2 + [SPEECH] * 5 + [SILENCE] * 3)
    assert first_end(events) == 9
    assert len(asked) == 2


# ---------------------------------------------------------------- blips during a pause


def test_single_blip_in_a_pause_does_not_restart_it() -> None:
    # A one-frame noise blip mid-pause must not reset the pause (resume needs 160 ms).
    probs = [SPEECH] * 6 + [SILENCE] * 3 + [SPEECH] + [SILENCE] * 2
    assert first_end(feed(make(resume_ms=160), probs)) == 10  # the blip counts as pause
    assert first_end(feed(make(resume_ms=80), probs)) is None  # old: the pause restarted


def test_real_speech_after_a_pause_resumes_the_turn() -> None:
    probs = [SPEECH] * 6 + [SILENCE] * 3 + [SPEECH] * 3 + [SILENCE] * 2
    assert first_end(feed(make(resume_ms=160), probs)) is None


def test_short_gaps_between_words_never_add_up_to_a_pause() -> None:
    # word, 1-frame gap, word, ... : every gap is under the 240 ms pause
    probs = ([SPEECH] * 3 + [SILENCE] * 2) * 8 + [SPEECH] * 2  # 160 ms gaps
    ep, asked = smart([0.9])
    assert first_end(feed(ep, probs)) is None
    assert asked == []  # Smart Turn was never even consulted
