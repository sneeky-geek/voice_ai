"""OpenAI Whisper large-v3-turbo running on Apple Silicon via MLX."""

from __future__ import annotations

import mlx_whisper
import numpy as np

from tommy.audio import AudioFrame
from tommy.mlx_thread import on_mlx_thread
from tommy.stt import Transcript


class WhisperSTT:
    name = "whisper"

    def __init__(self, repo: str, language: str = "en") -> None:
        self._repo = repo
        self._language = language

    @on_mlx_thread
    def transcribe(self, audio: AudioFrame) -> Transcript:
        result = mlx_whisper.transcribe(
            audio.astype(np.float32) / 32768.0,
            path_or_hf_repo=self._repo,
            language=self._language,
            temperature=0.0,  # greedy decoding: fastest, no retries
            condition_on_previous_text=False,
        )
        return Transcript(text=str(result["text"]).strip())

    def warm_up(self) -> None:
        self.transcribe(np.zeros(16_000, dtype=np.int16))
