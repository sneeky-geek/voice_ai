"""Where local model files live. Download them with: uv run python scripts/download_models.py"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = REPO_ROOT / "models"  # gitignored

# openWakeWord: shared feature models + Silero VAD + wake word models (.onnx)
OWW_DIR = MODELS_DIR / "openwakeword"
OWW_MELSPEC = OWW_DIR / "melspectrogram.onnx"
OWW_EMBEDDING = OWW_DIR / "embedding_model.onnx"
SILERO_VAD = OWW_DIR / "silero_vad.onnx"
SMART_TURN_REPO = "pipecat-ai/smart-turn-v3"
SMART_TURN_FILE = "smart-turn-v3.2-cpu.onnx"
SMART_TURN = MODELS_DIR / "smart_turn" / SMART_TURN_FILE

# Speech-to-text and text-to-speech models are fetched from Hugging Face into its cache
# (~/.cache/huggingface).
KOKORO_REPO = "mlx-community/Kokoro-82M-bf16"
PARAKEET_REPO = "mlx-community/parakeet-tdt-0.6b-v2"
WHISPER_REPO = "mlx-community/whisper-large-v3-turbo"


def wake_model_path(name: str) -> Path:
    return OWW_DIR / f"{name}.onnx"


def missing_files(wake_model: str) -> list[Path]:
    required = [
        OWW_MELSPEC,
        OWW_EMBEDDING,
        SILERO_VAD,
        SMART_TURN,
        wake_model_path(wake_model),
    ]
    return [p for p in required if not p.exists()]
