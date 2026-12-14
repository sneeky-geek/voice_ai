"""Download every local model Tommy needs: uv run python scripts/download_models.py

- openWakeWord feature models, Silero VAD and the stand-in "hey jarvis" wake word
- Smart Turn v3 end-of-turn model (8 MB)
- Kokoro text-to-speech (MLX) from Hugging Face (~350 MB)
- Parakeet and Whisper speech-to-text models from Hugging Face (~1.2 GB + ~1.6 GB)

Safe to re-run: files that already exist are skipped.
"""

from __future__ import annotations

import argparse

from tommy import models


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-stt", action="store_true", help="skip the large STT models")
    args = parser.parse_args()

    print("openWakeWord + Silero VAD")
    from openwakeword.utils import download_models

    download_models(model_names=["hey_jarvis_v0.1"], target_directory=str(models.OWW_DIR))

    from huggingface_hub import hf_hub_download, snapshot_download

    print(f"Smart Turn end-of-turn model: {models.SMART_TURN_FILE}")
    hf_hub_download(
        models.SMART_TURN_REPO, models.SMART_TURN_FILE, local_dir=models.SMART_TURN.parent
    )

    repos = [models.KOKORO_REPO]
    if not args.skip_stt:
        repos += [models.PARAKEET_REPO, models.WHISPER_REPO]
    for repo in repos:
        print(f"Hugging Face: {repo}")
        snapshot_download(repo)

    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
