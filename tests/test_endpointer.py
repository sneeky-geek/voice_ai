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


def make(**kw: int) -> Endpointer:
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
