"""Speech levelling: even loudness, peak headroom and click-free edges."""

import numpy as np

from tommy.tts.levels import PEAK_LIMIT, TARGET_RMS_DB, smooth


def tone(amp: float, n: int = 24_000) -> np.ndarray:
    return (amp * np.sin(np.linspace(0, 400 * np.pi, n))).astype(np.float32)


def rms_db(x: np.ndarray) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(x[np.abs(x) > 1e-3] ** 2))))


def test_quiet_and_loud_voices_come_out_equally_loud() -> None:
    quiet, loud = smooth(tone(0.05)), smooth(tone(0.3))
    assert abs(rms_db(quiet) - TARGET_RMS_DB) < 0.5
    assert abs(rms_db(loud) - rms_db(quiet)) < 0.5


def test_peaks_keep_headroom() -> None:
    spiky = tone(0.05)
    spiky[1000] = 0.9  # one loud click must not be pushed into clipping
    assert np.max(np.abs(smooth(spiky))) <= PEAK_LIMIT + 1e-6


def test_edges_fade_to_silence() -> None:
    out = smooth(np.full(24_000, 0.2, np.float32))
    assert out[0] == 0.0 and out[-1] == 0.0


def test_empty_and_silent_audio() -> None:
    assert len(smooth(np.zeros(0, np.float32))) == 0
    assert not np.any(smooth(np.zeros(100, np.float32)))
