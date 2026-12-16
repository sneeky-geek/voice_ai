"""Drives the on-screen orb from the voice loop.

The orb runs in its own process (macOS wants the main thread for windows, and the voice
loop must never wait for drawing). A small thread samples what Tommy is doing 30 times a
second and writes JSON lines to the orb's stdin; a click on the orb comes back as a line
on its stdout. If the orb crashes or can't start, Tommy carries on without it.
"""

from __future__ import annotations

import json
import logging
import math
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Protocol

import numpy as np

from tommy.audio import AudioFrame

log = logging.getLogger(__name__)

TICK_S = 1 / 30
# Voice energy lives in these bands (Hz): chest, vowels, consonants.
BANDS_HZ = ((80, 350), (350, 1400), (1400, 6000))
BAND_FLOOR_DB, BAND_TOP_DB = -58.0, -22.0
MIC_FLOOR_DB, MIC_TOP_DB = -55.0, -18.0


@dataclass(frozen=True)
class OrbFrame:
    """One update for the orb. Levels are 0-1."""

    state: str = "idle"  # idle | listening | thinking | speaking
    level: float = 0.0
    bands: tuple[float, float, float] = (0.0, 0.0, 0.0)
    you: str = ""
    tommy: str = ""


def unit(db: float, floor: float, top: float) -> float:
    return round(min(1.0, max(0.0, (db - floor) / (top - floor))), 3)


def mic_level(db: float) -> float:
    return unit(db, MIC_FLOOR_DB, MIC_TOP_DB)


def voice_bands(samples: AudioFrame, sample_rate: int) -> tuple[float, float, float]:
    """How strong the low, middle and high parts of this bit of speech are."""
    n = len(samples)
    if n == 0 or not samples.any():
        return (0.0, 0.0, 0.0)
    window = np.hanning(n)
    power = np.abs(np.fft.rfft(samples / 32768.0 * window)) ** 2 * 2 / (n * np.sum(window**2))
    freqs = np.fft.rfftfreq(n, 1 / sample_rate)
    low, mid, high = (
        unit(
            10 * math.log10(float(power[(freqs >= a) & (freqs < b)].sum()) + 1e-12),
            BAND_FLOOR_DB,
            BAND_TOP_DB,
        )
        for a, b in BANDS_HZ
    )
    return (low, mid, high)


class TalkingLoop(Protocol):
    @property
    def state(self) -> str: ...
    @property
    def mic_db(self) -> float: ...
    @property
    def captions(self) -> tuple[str, str]: ...


class PlayingSpeaker(Protocol):
    sample_rate: int

    def now_playing(self) -> AudioFrame: ...


def voice_loop_sampler(loop: TalkingLoop, speaker: PlayingSpeaker) -> Callable[[], OrbFrame]:
    """Reads what the voice loop is doing. Runs on the orb's thread: it only looks."""

    def sample() -> OrbFrame:
        state = str(loop.state)
        if state == "idle":
            return OrbFrame()
        you, tommy = loop.captions
        speaking = state == "speaking"
        return OrbFrame(
            state=state,
            level=mic_level(loop.mic_db) if state == "listening" else 0.0,
            bands=voice_bands(speaker.now_playing(), speaker.sample_rate)
            if speaking
            else (0.0, 0.0, 0.0),
            you=you,
            tommy=tommy,
        )

    return sample


class Overlay:
    def __init__(
        self,
        sample: Callable[[], OrbFrame],
        on_click: Callable[[], None] = lambda: None,
        command: list[str] | None = None,
    ) -> None:
        self._sample = sample
        self._on_click = on_click
        self._command = command or [sys.executable, "-m", "tommy.ui.mac_host"]
        self._stop = threading.Event()
        self._process: subprocess.Popen[str] | None = None
        self._sender: threading.Thread | None = None

    def start(self) -> None:
        try:
            self._process = subprocess.Popen(
                self._command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                bufsize=1,
                start_new_session=True,  # Ctrl+C reaches Tommy, which then closes the orb
            )
        except OSError as e:
            log.warning("Couldn't show the orb: %s", e)
            return
        self._sender = threading.Thread(target=self._send, name="orb-send", daemon=True)
        self._sender.start()
        threading.Thread(target=self._receive, name="orb-clicks", daemon=True).start()

    def close(self) -> None:
        self._stop.set()
        if self._sender:
            self._sender.join(timeout=1)
        if self._process is None:
            return
        try:
            assert self._process.stdin is not None
            self._process.stdin.close()  # the orb quits when its input ends
        except OSError:
            pass
        try:
            self._process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()

    def _send(self) -> None:
        assert self._process is not None and self._process.stdin is not None
        last: OrbFrame | None = None
        try:
            while not self._stop.wait(TICK_S):
                frame = self._sample()
                if frame != last:  # nothing is sent while Tommy is idle
                    self._process.stdin.write(json.dumps(asdict(frame)) + "\n")
                    last = frame
        except (OSError, ValueError):
            if not self._stop.is_set():
                log.warning("The orb closed; Tommy keeps working without it.")
        except Exception:
            log.exception("The orb stopped updating")

    def _receive(self) -> None:
        assert self._process is not None and self._process.stdout is not None
        for line in self._process.stdout:
            if line.strip() == "click":
                self._on_click()
