"""Record your voice for each eval case: uv run python evals/record.py

Shows each command that has no recording yet. Press Enter to start recording,
say the command, press Enter to stop. Saves 16 kHz mono WAV to
evals/audio/<id>.wav. Type "s" + Enter to skip a case, "q" + Enter to quit.

macOS will ask your terminal for microphone permission the first time.
"""

from __future__ import annotations

import numpy as np
import sounddevice as sd
import soundfile as sf

from tommy.config import Settings
from tommy.eval.cases import AUDIO_DIR, load_cases


def record_until_enter(sample_rate: int) -> np.ndarray:
    chunks: list[np.ndarray] = []

    def callback(indata: np.ndarray, frames: int, time: object, status: object) -> None:
        chunks.append(indata.copy())

    with sd.InputStream(samplerate=sample_rate, channels=1, dtype="int16", callback=callback):
        input("  recording... press Enter to stop ")
    return np.concatenate(chunks) if chunks else np.zeros((0, 1), dtype=np.int16)


def main() -> int:
    settings = Settings()
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    todo = [c for c in load_cases() if not c.has_audio]
    print(f"{len(todo)} cases without audio.\n")

    for i, case in enumerate(todo, 1):
        print(f'[{i}/{len(todo)}] {case.id}: "{case.text}"')
        choice = input("  Enter = record, s = skip, q = quit: ").strip().lower()
        if choice == "q":
            break
        if choice == "s":
            continue
        audio = record_until_enter(settings.sample_rate)
        seconds = len(audio) / settings.sample_rate
        if seconds < 0.3:
            print("  too short, skipped\n")
            continue
        sf.write(case.audio_path, audio, settings.sample_rate, subtype="PCM_16")
        print(f"  saved {case.audio_path.name} ({seconds:.1f}s)\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
