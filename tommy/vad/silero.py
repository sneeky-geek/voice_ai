"""Silero VAD (ONNX), via the copy bundled with openWakeWord."""

from __future__ import annotations

from pathlib import Path

from openwakeword.vad import VAD

from tommy.audio import AudioFrame


class SileroVAD:
    # Silero scores audio in sub-chunks; two 40 ms chunks per 80 ms frame.
    _CHUNK = 640

    def __init__(self, model_path: Path) -> None:
        self._vad = VAD(model_path=str(model_path))

    def speech_prob(self, frame: AudioFrame) -> float:
        return float(self._vad.predict(frame, frame_size=self._CHUNK))

    def reset(self) -> None:
        self._vad.reset_states()
