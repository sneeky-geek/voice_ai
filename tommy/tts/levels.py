"""Make synthesized speech sound even: same loudness, no clicks between sentences."""

from __future__ import annotations

import numpy as np

TARGET_RMS_DB = -20.0  # every sentence and voice at the same loudness
PEAK_LIMIT = 0.89  # -1 dBFS: headroom so small laptop speakers don't distort
FADE_S = 0.006  # soft start and end, so sentences join without clicks


def smooth(audio: np.ndarray, rate: int = 24_000) -> np.ndarray:
    """Even out loudness (Kokoro voices differ by ~6 dB) and soften the edges."""
    if len(audio) == 0:
        return audio
    voiced = audio[np.abs(audio) > 1e-3]
    rms = float(np.sqrt(np.mean(np.square(voiced if len(voiced) else audio))))
    peak = float(np.max(np.abs(audio)))
    if rms > 1e-6 and peak > 1e-6:
        audio = audio * min(10 ** (TARGET_RMS_DB / 20) / rms, PEAK_LIMIT / peak)
    n = min(int(FADE_S * rate), len(audio) // 2)
    if n:
        ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
        audio = audio.copy()
        audio[:n] *= ramp
        audio[-n:] *= ramp[::-1]
    return audio.astype(np.float32)
