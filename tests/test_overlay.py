"""The orb's driver: levels, what gets sent, clicks, and surviving a crashed window."""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

import numpy as np

from tommy.audio import AudioFrame
from tommy.ui.overlay import OrbFrame, Overlay, mic_level, voice_bands, voice_loop_sampler

RATE = 24_000


def tone(hz: float) -> AudioFrame:
    t = np.arange(1024) / RATE
    samples: AudioFrame = (0.2 * 32767 * np.sin(2 * np.pi * hz * t)).astype(np.int16)
    return samples


def wait_for(check: object, seconds: float = 5) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():  # type: ignore[operator]
            return
        time.sleep(0.02)
    raise AssertionError("timed out")


def test_mic_level_is_clamped() -> None:
    assert mic_level(-120) == 0
    assert mic_level(0) == 1
    assert 0 < mic_level(-35) < 1


def test_bands_tell_low_from_high() -> None:
    low, _, high = voice_bands(tone(200), RATE)
    assert low > 0.8 and high < 0.2
    low, _, high = voice_bands(tone(3000), RATE)
    assert high > 0.8 and low < 0.2


def test_silence_has_no_bands() -> None:
    assert voice_bands(np.zeros(512, dtype=np.int16), RATE) == (0, 0, 0)
    assert voice_bands(np.zeros(0, dtype=np.int16), RATE) == (0, 0, 0)


class FakeLoop:
    state = "idle"
    mic_db = -20.0
    captions = ("hi", "hello")


class FakeSpeaker:
    sample_rate = RATE

    def now_playing(self) -> AudioFrame:
        return tone(200)


def test_sampler_follows_the_mic_then_the_voice() -> None:
    loop = FakeLoop()
    sample = voice_loop_sampler(loop, FakeSpeaker())
    assert sample() == OrbFrame()
    loop.state = "listening"
    assert sample().level > 0.8 and sample().bands == (0, 0, 0)
    loop.state = "speaking"
    assert sample().level == 0 and sample().bands[0] > 0.8
    assert sample().tommy == "hello"


def child(code: str) -> list[str]:
    return [sys.executable, "-c", code]


def test_sends_only_changes_and_receives_clicks(tmp_path: Path) -> None:
    out = tmp_path / "lines"
    clicked = threading.Event()
    frames = [OrbFrame("listening", level=0.5)]
    code = (
        "import sys\nprint('click', flush=True)\n"
        f"f = open({str(out)!r}, 'w')\n"
        "for line in sys.stdin: f.write(line); f.flush()"
    )
    overlay = Overlay(lambda: frames[0], on_click=clicked.set, command=child(code))
    overlay.start()
    assert clicked.wait(5)
    wait_for(lambda: out.exists() and out.read_text())
    time.sleep(0.2)
    frames[0] = OrbFrame("thinking")
    wait_for(lambda: "thinking" in out.read_text())
    overlay.close()
    sent = [json.loads(line)["state"] for line in out.read_text().splitlines()]
    assert sent == ["listening", "thinking"]


def test_survives_the_window_crashing_or_missing() -> None:
    levels = iter(range(10**9))
    overlay = Overlay(
        lambda: OrbFrame("listening", level=next(levels)), command=child("raise SystemExit(1)")
    )
    overlay.start()
    time.sleep(0.5)
    overlay.close()

    missing = Overlay(OrbFrame, command=["/no/such/program"])
    missing.start()
    missing.close()
