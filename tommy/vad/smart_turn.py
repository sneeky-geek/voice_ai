"""Smart Turn v3: "has the user finished speaking, or just paused?" from the audio itself.

Silence alone can't tell a finished sentence ("Play Blinding Lights.") from a pause in
the middle of one ("Play… um… the song from…"). Smart Turn listens to how the speech
ends (intonation, trailing words, filler sounds) and returns the probability that the
turn is complete. It's an 8M-parameter model (Whisper Tiny encoder + a small classifier,
int8 ONNX, BSD-2 licence) that runs on the CPU in ~10-20 ms.

Model: https://huggingface.co/pipecat-ai/smart-turn-v3 (inference follows the reference
code in https://github.com/pipecat-ai/smart-turn).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
from numpy.typing import NDArray

SAMPLE_RATE = 16_000
WINDOW_S = 8  # the model looks at the last 8 seconds


class SmartTurn:
    def __init__(self, model_path: Path) -> None:
        from transformers import WhisperFeatureExtractor

        opts = ort.SessionOptions()
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        opts.inter_op_num_threads = 1
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self._session = ort.InferenceSession(
            str(model_path), sess_options=opts, providers=["CPUExecutionProvider"]
        )
        self._features = WhisperFeatureExtractor(chunk_length=WINDOW_S)  # type: ignore[no-untyped-call]

    def complete_probability(self, audio: NDArray[Any]) -> float:
        """Probability (0-1) that the speech in `audio` (16 kHz mono) is a finished turn.

        Accepts the microphone's int16 frames or float audio in [-1, 1].
        """
        if audio.dtype == np.int16:
            audio = audio.astype(np.float32) / 32768.0
        audio = audio.astype(np.float32, copy=False)
        n = WINDOW_S * SAMPLE_RATE
        audio = audio[-n:] if len(audio) > n else np.pad(audio, (n - len(audio), 0))
        feats = self._features(
            audio,
            sampling_rate=SAMPLE_RATE,
            return_tensors="np",
            padding="max_length",
            max_length=n,
            truncation=True,
            do_normalize=True,
        ).input_features.astype(np.float32)
        out = self._session.run(None, {"input_features": feats})
        return float(np.asarray(out[0]).reshape(-1)[0])

    def warm_up(self) -> None:
        self.complete_probability(np.zeros(SAMPLE_RATE, dtype=np.float32))
