"""NVIDIA Parakeet TDT (0.6B, English) running on Apple Silicon via MLX."""

from __future__ import annotations

import mlx.core as mx
import numpy as np
from parakeet_mlx import from_pretrained
from parakeet_mlx.audio import get_logmel

from tommy.audio import AudioFrame
from tommy.mlx_thread import on_mlx_thread
from tommy.stt import Transcript


class ParakeetSTT:
    name = "parakeet"

    @on_mlx_thread
    def __init__(self, repo: str) -> None:
        self._model = from_pretrained(repo)

    @on_mlx_thread
    def transcribe(self, audio: AudioFrame) -> Transcript:
        # float32: the mel-spectrogram step fails on bfloat16 input in parakeet-mlx 0.8.1.
        samples = mx.array(audio.astype(np.float32) / 32768.0)
        mel = get_logmel(samples, self._model.preprocessor_config)
        result = self._model.generate(mel)[0]
        return Transcript(text=str(result.text).strip())

    def warm_up(self) -> None:
        self.transcribe(np.zeros(16_000, dtype=np.int16))
