"""``tommy --orb-demo``: show every look of the orb, with Tommy's real voice."""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import AsyncIterator

from tommy.audio.io import Speaker
from tommy.tts import TextToSpeech
from tommy.ui.overlay import OrbFrame, Overlay, voice_bands

YOU = "What can you do?"
TOMMY = (
    "I can play your music, open your apps, and look things up. "
    "While I talk, this orb moves with my voice. Click it to interrupt me."
)


async def _once(text: str) -> AsyncIterator[str]:
    yield text


def pretend_speech(t: float) -> float:
    """A mic level that rises and falls like syllables."""
    return max(0.0, 0.5 + 0.35 * math.sin(t * 13) + 0.25 * math.sin(t * 5.3))


async def run_demo(tts: TextToSpeech, output_device: int | str | None = None) -> None:
    print("Preparing the voice…")
    chunks = [chunk async for chunk in tts.synthesize(_once(TOMMY))]
    speaker = Speaker(tts.sample_rate, device=output_device)
    stage, talking_from = "listening", math.inf
    stopped = asyncio.Event()
    events = asyncio.get_running_loop()

    def sample() -> OrbFrame:
        if stage == "listening":
            t = time.perf_counter() - talking_from
            return OrbFrame(stage, level=round(pretend_speech(t), 3) if t > 0 else 0.0)
        if stage == "thinking":
            return OrbFrame(stage, you=YOU)
        if stage == "speaking":
            bands = voice_bands(speaker.now_playing(), speaker.sample_rate)
            return OrbFrame(stage, bands=bands, you=YOU, tommy=TOMMY)
        return OrbFrame()

    def clicked() -> None:
        speaker.stop_now()
        events.call_soon_threadsafe(stopped.set)

    async def stay(seconds: float) -> None:
        try:
            await asyncio.wait_for(stopped.wait(), seconds)
        except TimeoutError:
            return

    overlay = Overlay(sample, on_click=clicked)
    overlay.start()
    try:
        print("Listening: breathing while it waits for you…")
        await stay(7)
        print("Listening: following your voice (simulated)…")
        talking_from = time.perf_counter()
        await stay(3)
        print("Thinking…")
        stage = "thinking"
        await stay(2.5)
        if not stopped.is_set():
            print("Speaking: moving with Tommy's real voice. Click the orb to interrupt.")
            stage = "speaking"
            for chunk in chunks:
                speaker.play(chunk)
            await speaker.wait_until_done()
        stage = "idle"
        await asyncio.sleep(0.7)
    finally:
        overlay.close()
        speaker.close()
