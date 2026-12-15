"""Audio for evals: synthetic voices, background noise and mixing.

Real recordings of the user (evals/audio/<id>.wav) are the gold standard. Until there
are enough, each command is spoken by Kokoro in a rotating set of voices (US and UK,
male and female) and speeds, then mixed with noise:

- clean:  a quiet room
- noise:  steady pink noise (fan, AC, laptop fan) at 15 dB SNR
- babble: other people talking (Kokoro voices saying unrelated sentences) at 20 dB SNR,
  like a TV in the background; `babble_hard` is 15 dB, people talking nearby

SNR (signal-to-noise ratio) compares the loudness of the command to the noise: at
20 dB the command is 10x louder than the background (by amplitude), at 15 dB ~5.6x.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf
from numpy.typing import NDArray
from scipy.signal import resample_poly  # type: ignore[import-untyped]

from tommy.audio import AudioFrame

SAMPLE_RATE = 16_000
Float = NDArray[np.float32]

VOICES = ("am_michael", "af_heart", "bm_george", "bf_emma", "am_adam", "af_sarah")
SPEEDS = (1.0, 1.15, 0.9)
BABBLE_LINES = (
    "I think the meeting got moved to Thursday afternoon.",
    "Did you see how expensive the tickets were this year?",
    "We should probably order dinner before it gets too late.",
    "My sister is visiting next weekend with the kids.",
    "The traffic on the way back was absolutely terrible.",
    "Honestly I preferred the first season of that show.",
)


@dataclass(frozen=True)
class Condition:
    name: str
    noise: str | None = None  # "pink" | "babble"
    snr_db: float | None = None


CONDITIONS = {
    "clean": Condition("clean"),
    "noise": Condition("noise", "pink", 15.0),
    "babble": Condition("babble", "babble", 20.0),
    # Optional, harder: people talking nearby.
    "babble_hard": Condition("babble_hard", "babble", 15.0),
}


def to_float(audio: AudioFrame) -> Float:
    return (audio.astype(np.float32) / 32768.0).astype(np.float32)


def to_int16(audio: Float) -> AudioFrame:
    out: AudioFrame = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
    return out


def rms(x: Float) -> float:
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if len(x) else 0.0


def pink_noise(n: int, rng: np.random.Generator) -> Float:
    """Noise with power falling as 1/f, like fans and air conditioning."""
    spectrum = np.fft.rfft(rng.standard_normal(n))
    f = np.arange(len(spectrum), dtype=np.float64)
    f[0] = 1.0
    noise = np.fft.irfft(spectrum / np.sqrt(f), n)
    out: Float = (noise / (np.max(np.abs(noise)) + 1e-9)).astype(np.float32)
    return out


def fit_length(noise: Float, n: int, rng: np.random.Generator) -> Float:
    """Loop the noise if it's short, then take a random n-sample window."""
    if len(noise) < n:
        noise = np.tile(noise, n // len(noise) + 1)
    start = int(rng.integers(0, len(noise) - n + 1))
    return noise[start : start + n]


def mix_at_snr(speech: Float, noise: Float, snr_db: float) -> Float:
    """Add noise so the command is `snr_db` decibels louder than it (by RMS).

    Loudness is measured on the voiced samples only, not the silent padding around them.
    """
    voiced = speech[np.abs(speech) > 1e-4]
    target = rms(voiced if len(voiced) else speech) / (10 ** (snr_db / 20))
    mixed = speech + noise * (target / (rms(noise) + 1e-12))
    peak = float(np.max(np.abs(mixed)))
    return (mixed / peak * 0.95 if peak > 0.95 else mixed).astype(np.float32)


def pad(speech: Float, lead_s: float = 0.4, tail_s: float = 2.6) -> Float:
    """Silence before and after, as the mic hears it (noise gets mixed over the padding)."""
    return np.concatenate([
        np.zeros(int(lead_s * SAMPLE_RATE), np.float32), speech,
        np.zeros(int(tail_s * SAMPLE_RATE), np.float32),
    ])  # fmt: skip


def apply(
    speech: Float, condition: Condition, rng: np.random.Generator, babble: Float | None = None
) -> Float:
    if condition.noise is None or condition.snr_db is None:
        return speech
    if condition.noise == "pink":
        noise = pink_noise(len(speech), rng)
    elif condition.noise == "babble":
        if babble is None:
            raise ValueError("babble noise needs the babble track")
        noise = fit_length(babble, len(speech), rng)
    else:
        raise ValueError(f"unknown noise {condition.noise}")
    return mix_at_snr(speech, noise, condition.snr_db)


def voice_for(index: int) -> tuple[str, float]:
    """A deterministic voice and speed for case number `index`."""
    return VOICES[index % len(VOICES)], SPEEDS[(index // len(VOICES)) % len(SPEEDS)]


Speak = Callable[..., AudioFrame]  # KokoroTTS.speak_sentence: 24 kHz int16


class SyntheticSpeech:
    """Kokoro speech at 16 kHz, cached on disk so repeat runs don't re-synthesize."""

    def __init__(self, speak: Speak, cache_dir: Path) -> None:
        self._speak = speak
        self._cache = cache_dir
        self._cache.mkdir(parents=True, exist_ok=True)

    def say(self, text: str, voice: str, speed: float) -> Float:
        key = hashlib.sha1(f"{voice}|{speed}|{text}".encode()).hexdigest()[:16]
        path = self._cache / f"{key}.wav"
        if path.exists():
            data, _ = sf.read(path, dtype="float32")
            cached: Float = np.asarray(data, dtype=np.float32)
            return cached
        audio24 = to_float(self._speak(text, voice=voice, speed=speed))
        audio: Float = np.asarray(resample_poly(audio24, 2, 3), dtype=np.float32)
        sf.write(path, audio, SAMPLE_RATE)
        return audio

    def babble(self, seconds: float = 12.0, talkers: int = 3) -> Float:
        """Several people talking at once, mixed into one track."""
        rng = np.random.default_rng(7)
        n = int(seconds * SAMPLE_RATE)
        track = np.zeros(n, np.float32)
        for t in range(talkers):
            voice = VOICES[(t * 2 + 1) % len(VOICES)]
            talk = np.concatenate([self.say(line, voice, 1.0) for line in BABBLE_LINES])
            track += fit_length(talk, n, rng) / talkers
        return track


def load_recording(path: Path) -> Float:
    data, sr = sf.read(path, dtype="float32", always_2d=True)
    mono: Float = np.asarray(data, dtype=np.float32).mean(axis=1).astype(np.float32)
    if sr != SAMPLE_RATE:
        mono = resample_poly(mono, SAMPLE_RATE, sr).astype(np.float32)
    return mono
