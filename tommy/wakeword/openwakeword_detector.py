"""openWakeWord implementation of WakeWordDetector (ADR 0004)."""

from __future__ import annotations

import time
from pathlib import Path

from openwakeword.model import Model

from tommy.audio import AudioFrame
from tommy.wakeword import WakeEvent


class OpenWakeWordDetector:
    def __init__(
        self,
        model_path: Path,
        *,
        melspec_path: Path,
        embedding_path: Path,
        threshold: float = 0.5,
    ) -> None:
        self._name = model_path.stem
        self._threshold = threshold
        self._model = Model(
            wakeword_models=[str(model_path)],
            inference_framework="onnx",
            melspec_model_path=str(melspec_path),
            embedding_model_path=str(embedding_path),
        )

    @property
    def keyword(self) -> str:
        return self._name

    def process(self, frame: AudioFrame) -> WakeEvent | None:
        scores = self._model.predict(frame)
        score = float(scores[self._name])
        if score >= self._threshold:
            return WakeEvent(self._name, score, time.perf_counter_ns())
        return None

    def reset(self) -> None:
        # Clears the score history so one utterance can't trigger twice.
        self._model.reset()
