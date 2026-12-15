"""Loudness gate and speech trimming: background talk must not count as the user."""

import numpy as np

from tommy.audio import AudioFrame
from tommy.vad.level_gate import LevelGate, frame_db, speech_span


def tone(db: float, n: int = 1280) -> AudioFrame:
    """A frame whose RMS level is `db` dBFS."""
    amp = 10 ** (db / 20) * 32768 * np.sqrt(2)
    out: AudioFrame = (amp * np.sin(np.linspace(0, 40 * np.pi, n))).astype(np.int16)
    return out


def test_frame_db_measures_rms_level() -> None:
    assert abs(frame_db(tone(-20)) - -20) < 0.5
    assert frame_db(np.zeros(1280, np.int16)) < -150


def test_quiet_speech_after_loud_speech_is_gated() -> None:
    gate = LevelGate(range_db=18)
    assert gate.gate(tone(-20), 0.9) == 0.9  # the user
    assert gate.gate(tone(-30), 0.9) == 0.9  # quieter syllable, still the user
    assert gate.gate(tone(-45), 0.9) == 0.0  # background talk
    assert gate.gate(tone(-45), 0.2) == 0.2  # not speech anyway: passed through


def test_reset_forgets_the_reference_level() -> None:
    gate = LevelGate(range_db=18)
    gate.gate(tone(-10), 0.9)
    gate.reset()
    assert gate.gate(tone(-40), 0.9) == 0.9


def test_disabled_gate_passes_everything() -> None:
    assert LevelGate(range_db=None).gate(tone(-60), 0.9) == 0.9


def test_speech_span_drops_background_before_and_after() -> None:
    # background (-45 dB, voiced) | user (-20 dB) | background
    levels = [-45.0] * 10 + [-20.0] * 5 + [-45.0] * 10
    probs = [0.9] * 25
    assert speech_span(levels, probs, range_db=18, before=2, after=3) == (8, 18)


def test_speech_span_keeps_everything_when_nothing_is_voiced() -> None:
    assert speech_span([-50.0] * 4, [0.1] * 4, range_db=18) == (0, 4)
    assert speech_span([], [], range_db=18) == (0, 0)


def test_speech_span_without_gate_trims_only_silence() -> None:
    levels = [-90.0] * 5 + [-45.0] * 3 + [-20.0] * 3 + [-90.0] * 5
    probs = [0.0] * 5 + [0.9] * 6 + [0.0] * 5
    assert speech_span(levels, probs, range_db=None, before=1, after=1) == (4, 12)
