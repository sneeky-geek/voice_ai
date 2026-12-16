"""Kokoro-82M text-to-speech on Apple Silicon via MLX (mlx-audio).

Runs on the M3 GPU: ~110-240 ms per short sentence, about 3x faster than the
ONNX/CPU build (see ADR 0006). Text is turned into phonemes by misaki (with
spaCy's small English model), then Kokoro generates 24 kHz audio.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import numpy as np
from mlx_audio.tts.utils import load

from tommy.audio import AudioFrame
from tommy.mlx_thread import on_mlx_thread
from tommy.tts.levels import smooth
from tommy.tts.sentences import SentenceBuffer


class KokoroTTS:
    sample_rate = 24_000  # Kokoro's native output rate

    @on_mlx_thread
    def __init__(self, repo: str, *, voice: str, speed: float = 1.0) -> None:
        self._model = load(repo)
        self._voice = voice
        self._ready: dict[str, AudioFrame] = {}  # short replies, kept after first use
        self._speed = speed  # Kokoro voices: a* = American, b* = British English accent

    @on_mlx_thread
    def speak_sentence(
        self, text: str, *, voice: str | None = None, speed: float | None = None
    ) -> AudioFrame:
        """Speak one sentence. `voice` / `speed` override the defaults (used by evals)."""
        voice = voice or self._voice
        lang = "b" if voice.startswith("b") else "a"
        parts = [
            np.asarray(result.audio, dtype=np.float32)
            for result in self._model.generate(
                text=text, voice=voice, speed=speed or self._speed, lang_code=lang
            )
        ]
        audio = np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)
        samples: AudioFrame = (np.clip(smooth(audio), -1.0, 1.0) * 32767).astype(np.int16)
        return samples

    async def _speak(self, sentence: str) -> AudioFrame:
        if (audio := self._ready.get(sentence)) is None:
            audio = await asyncio.to_thread(self.speak_sentence, sentence)
            if len(sentence) <= 20 and len(self._ready) < 100:
                self._ready[sentence] = audio
        return audio

    async def synthesize(self, text: AsyncIterator[str]) -> AsyncIterator[AudioFrame]:
        buffer = SentenceBuffer()
        async for chunk in text:
            for sentence in buffer.push(chunk):
                yield await self._speak(sentence)
        for sentence in buffer.flush():
            yield await self._speak(sentence)

    def warm_up(self) -> None:
        for reply in ("Noted.", "Paused.", "Next song."):
            self._ready[reply] = self.speak_sentence(reply)
