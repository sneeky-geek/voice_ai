"""Microphone capture and speaker playback (PortAudio via sounddevice).

Both run on PortAudio's real-time audio thread. The mic hands frames to the asyncio
event loop through a queue; the speaker pulls samples from a thread-safe buffer, so
playback can be cut off instantly for barge-in.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections import deque
from collections.abc import AsyncIterator
from typing import Any, Protocol

import numpy as np
import sounddevice as sd

from tommy.audio import AudioFrame

TimedFrame = tuple[AudioFrame, int]  # (samples, perf_counter_ns when captured)


class Microphone:
    """Yields fixed-size 16 kHz mono int16 frames with their capture time."""

    def __init__(self, sample_rate: int, frame_samples: int, device: int | str | None = None):
        self._rate = sample_rate
        self._block = frame_samples
        self._device = device

    async def frames(self) -> AsyncIterator[TimedFrame]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[TimedFrame] = asyncio.Queue()

        def callback(indata: np.ndarray, frames: int, time_info: Any, status: Any) -> None:
            item = (indata[:, 0].copy(), time.perf_counter_ns())
            loop.call_soon_threadsafe(queue.put_nowait, item)

        stream = sd.InputStream(
            samplerate=self._rate,
            blocksize=self._block,
            channels=1,
            dtype="int16",
            latency="low",
            device=self._device,
            callback=callback,
        )
        with stream:
            while True:
                yield await queue.get()


class AudioOutput(Protocol):
    sample_rate: int

    def play(self, audio: AudioFrame) -> None: ...
    def stop_now(self) -> None: ...
    def take_first_played_ns(self) -> int | None: ...
    async def wait_until_done(self) -> None: ...


class Speaker:
    """Plays int16 mono audio; ``stop_now`` silences it within one audio block (~10 ms)."""

    def __init__(self, sample_rate: int, device: int | str | None = None) -> None:
        self.sample_rate = sample_rate
        self._lock = threading.Lock()
        self._chunks: deque[AudioFrame] = deque()
        self._pos = 0  # read position in the first chunk
        self._first_played_ns: int | None = None
        self._now_playing: AudioFrame = np.zeros(0, dtype=np.int16)  # last block sent out
        self._idle = threading.Event()
        self._idle.set()
        self._stream = sd.OutputStream(
            samplerate=sample_rate,
            channels=1,
            dtype="int16",
            # "high" (~33 ms on Mac speakers vs ~24 ms): a little more buffer so brief
            # stalls (GPU busy with the next sentence, memory pressure) don't crackle.
            latency="high",
            device=device,
            callback=self._callback,
        )
        self._stream.start()

    def _callback(self, outdata: np.ndarray, frames: int, time_info: Any, status: Any) -> None:
        out = outdata[:, 0]
        written = 0
        with self._lock:
            while written < frames and self._chunks:
                chunk = self._chunks[0]
                n = min(frames - written, len(chunk) - self._pos)
                out[written : written + n] = chunk[self._pos : self._pos + n]
                written += n
                self._pos += n
                if self._pos >= len(chunk):
                    self._chunks.popleft()
                    self._pos = 0
            if written and self._first_played_ns is None:
                self._first_played_ns = time.perf_counter_ns()
            if not self._chunks:
                self._idle.set()
        out[written:] = 0
        self._now_playing = out.copy()

    def play(self, audio: AudioFrame) -> None:
        if len(audio) == 0:
            return
        with self._lock:
            self._chunks.append(audio)
            self._idle.clear()

    def stop_now(self) -> None:
        with self._lock:
            self._chunks.clear()
            self._pos = 0
            self._idle.set()

    def now_playing(self) -> AudioFrame:
        """The block of samples playing right now (for the on-screen orb)."""
        return self._now_playing

    def take_first_played_ns(self) -> int | None:
        """When audio first reached the device since the last call (then resets)."""
        with self._lock:
            ts, self._first_played_ns = self._first_played_ns, None
            return ts

    async def wait_until_done(self) -> None:
        await asyncio.to_thread(self._idle.wait)

    def close(self) -> None:
        self._stream.stop()
        self._stream.close()


def beep(sample_rate: int, freq: float = 880.0, ms: int = 90, volume: float = 0.25) -> AudioFrame:
    """Short tone with fade in/out, played when the wake word is heard."""
    t = np.arange(int(sample_rate * ms / 1000)) / sample_rate
    tone = np.sin(2 * np.pi * freq * t)
    fade = np.minimum(1.0, np.minimum(t, t[::-1]) * 200)  # 5 ms ramps, no clicks
    samples: AudioFrame = (tone * fade * volume * 32767).astype(np.int16)
    return samples
