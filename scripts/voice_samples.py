"""Hear Tommy's candidate voices one after another, then pick one.

    uv run python scripts/voice_samples.py            # play every candidate
    uv run python scripts/voice_samples.py --no-play  # only save WAVs to logs/voice_samples/
    uv run tommy --voice "am_michael,am_fenrir"       # try your pick live

Kokoro rates its own voices: af_heart A, af_bella A-, the male voices C to C+. A name
with a comma is a blend: Kokoro averages the voices, which often smooths a rough one.
"""

from __future__ import annotations

import argparse
import time

import sounddevice as sd
import soundfile as sf

from tommy import models
from tommy.app import make_tts
from tommy.config import Settings

CANDIDATES = [
    ("am_michael", "male, American (the old default)"),
    ("af_heart", "current default: Kokoro's best-rated voice (female, American)"),
    ("af_bella", "second best-rated (female, American)"),
    ("am_fenrir", "male, American, deeper"),
    ("am_puck", "male, American, brighter"),
    ("am_michael,am_fenrir", "blend: michael + fenrir"),
    ("am_michael,am_puck", "blend: michael + puck"),
    ("am_fenrir,am_puck", "blend: fenrir + puck"),
    ("bm_fable,bm_george", "blend: British male"),
    ("am_michael,af_heart", "blend: michael + heart (softer, lower)"),
]

SAMPLE = (
    "Sure. Playing Blinding Lights by The Weeknd on Spotify. "
    "By the way, your timer has about five minutes left. Anything else?"
)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--no-play", action="store_true", help="save WAVs without playing them")
    p.add_argument("--text", default=SAMPLE, help="what the voices say")
    a = p.parse_args()

    tts = make_tts(Settings())
    tts.warm_up()
    out = models.REPO_ROOT / "logs" / "voice_samples"
    out.mkdir(parents=True, exist_ok=True)
    for i, (voice, note) in enumerate(CANDIDATES, 1):
        audio = tts.speak_sentence(a.text, voice=voice)
        path = out / f"{i:02d}_{voice.replace(',', '+')}.wav"
        sf.write(path, audio, tts.sample_rate)
        print(f"{i:2d}. {voice:22} {note}")
        if not a.no_play:
            sd.play(audio, tts.sample_rate)
            sd.wait()
            time.sleep(0.6)
    print(f"\nSaved to {out.relative_to(models.REPO_ROOT)}/. "
          'Try one live: uv run tommy --voice "<name>"')  # fmt: skip


if __name__ == "__main__":
    main()
