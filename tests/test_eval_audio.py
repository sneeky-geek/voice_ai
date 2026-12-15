"""Audio eval helpers: noise mixing, padding and voice rotation."""

import numpy as np
import pytest

from tommy.eval.audio import (
    CONDITIONS,
    SAMPLE_RATE,
    SPEEDS,
    VOICES,
    apply,
    fit_length,
    mix_at_snr,
    pad,
    pink_noise,
    rms,
    voice_for,
)


def speech(seconds: float = 1.0) -> np.ndarray:
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    return (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


@pytest.mark.parametrize("snr", [10.0, 20.0])
def test_mix_at_snr_hits_the_target(snr: float) -> None:
    rng = np.random.default_rng(0)
    s = pad(speech())
    noise = pink_noise(len(s), rng)
    mixed = mix_at_snr(s, noise, snr)
    added = mixed - s
    voiced = s[np.abs(s) > 1e-4]
    measured = 20 * np.log10(rms(voiced) / rms(added))
    assert abs(measured - snr) < 0.5  # judged on the command, not the padding


def test_mix_never_clips() -> None:
    s = speech() * 3  # already hot
    mixed = mix_at_snr(s, pink_noise(len(s), np.random.default_rng(1)), 0)
    assert np.max(np.abs(mixed)) <= 0.95 + 1e-6


def test_pad_adds_lead_and_tail() -> None:
    s = speech(0.5)
    assert len(pad(s, lead_s=0.4, tail_s=1.0)) == len(s) + int(1.4 * SAMPLE_RATE)


def test_fit_length_loops_short_noise() -> None:
    out = fit_length(np.ones(100, np.float32), 1000, np.random.default_rng(0))
    assert len(out) == 1000


def test_clean_condition_is_untouched_and_babble_needs_a_track() -> None:
    s = speech()
    rng = np.random.default_rng(0)
    assert apply(s, CONDITIONS["clean"], rng) is s
    with pytest.raises(ValueError):
        apply(s, CONDITIONS["babble"], rng)


def test_voice_for_rotates_voices_then_speeds() -> None:
    assert voice_for(0) == (VOICES[0], SPEEDS[0])
    assert voice_for(1)[0] == VOICES[1]
    assert voice_for(len(VOICES)) == (VOICES[0], SPEEDS[1])
    assert len({voice_for(i) for i in range(len(VOICES) * len(SPEEDS))}) == 18
