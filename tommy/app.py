"""Command-line entry point.

uv run tommy                       # start the voice loop
uv run tommy --stt whisper         # use Whisper instead of Parakeet
uv run tommy --barge-in speech     # interrupt by just talking (use headphones)
uv run tommy --say "Hello there"   # speak a sentence and exit
uv run tommy --list-devices        # show microphones and speakers
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable
from typing import TYPE_CHECKING, get_args

from tommy import __version__, models
from tommy.config import BargeInMode, Settings, SttBackend
from tommy.stt import SpeechToText

if TYPE_CHECKING:
    from tommy.tts.kokoro import KokoroTTS

log = logging.getLogger("tommy")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="tommy", description="Tommy voice assistant")
    p.add_argument("--version", action="version", version=f"tommy {__version__}")
    p.add_argument("--stt", choices=get_args(SttBackend), help="speech-to-text model")
    p.add_argument("--barge-in", choices=get_args(BargeInMode), help="how to interrupt Tommy")
    p.add_argument("--voice", help="Kokoro voice, e.g. am_michael, am_adam, af_heart, bm_george")
    p.add_argument("--wake-model", help="wake word model name in models/openwakeword/")
    p.add_argument("--wake-threshold", type=float, help="wake word score threshold (0-1)")
    p.add_argument("--silence-ms", type=int, help="silence that ends your turn")
    p.add_argument("--no-earcon", action="store_true", help="no beep on wake word")
    p.add_argument("--input-device", help="microphone name or index")
    p.add_argument("--output-device", help="speaker name or index")
    p.add_argument("--say", metavar="TEXT", help="speak TEXT and exit")
    p.add_argument("--list-devices", action="store_true", help="list audio devices and exit")
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args(argv)


def build_settings(args: argparse.Namespace) -> Settings:
    overrides = {
        "stt_backend": args.stt,
        "barge_in": args.barge_in,
        "tts_voice": args.voice,
        "wake_model": args.wake_model,
        "wake_threshold": args.wake_threshold,
        "end_of_turn_silence_ms": args.silence_ms,
        "earcon": False if args.no_earcon else None,
    }
    return Settings(**{k: v for k, v in overrides.items() if v is not None})


def device(value: str | None) -> int | str | None:
    return int(value) if value is not None and value.isdigit() else value


def make_stt(settings: Settings) -> SpeechToText:
    if settings.stt_backend == "whisper":
        from tommy.stt.whisper import WhisperSTT

        return WhisperSTT(settings.whisper_repo)
    from tommy.stt.parakeet import ParakeetSTT

    return ParakeetSTT(settings.parakeet_repo)


def make_tts(settings: Settings) -> KokoroTTS:
    from tommy.tts.kokoro import KokoroTTS

    return KokoroTTS(models.KOKORO_REPO, voice=settings.tts_voice, speed=settings.tts_speed)


def timed(label: str, fn: Callable[[], object]) -> None:
    start = time.perf_counter()
    fn()
    log.info("  %-28s %6.0f ms", label, (time.perf_counter() - start) * 1000)


async def one_shot(text: str) -> AsyncIterator[str]:
    yield text


async def say(settings: Settings, text: str, output_device: int | str | None) -> None:
    from tommy.audio.io import Speaker

    tts = make_tts(settings)
    speaker = Speaker(tts.sample_rate, device=output_device)
    async for chunk in tts.synthesize(one_shot(text)):
        speaker.play(chunk)
    await speaker.wait_until_done()
    speaker.close()


async def run_voice_loop(settings: Settings, args: argparse.Namespace) -> None:
    from tommy.audio.io import Microphone, Speaker
    from tommy.pipeline import VoiceLoop
    from tommy.telemetry.turn_log import TurnLogger
    from tommy.vad.silero import SileroVAD
    from tommy.wakeword.openwakeword_detector import OpenWakeWordDetector

    log.info("Loading models…")
    wake = OpenWakeWordDetector(
        models.wake_model_path(settings.wake_model),
        melspec_path=models.OWW_MELSPEC,
        embedding_path=models.OWW_EMBEDDING,
        threshold=settings.wake_threshold,
    )
    vad = SileroVAD(models.SILERO_VAD)
    stt = make_stt(settings)
    tts = make_tts(settings)
    timed(f"warm up STT ({stt.name})", stt.warm_up)
    timed("warm up TTS (kokoro)", tts.warm_up)

    speaker = Speaker(tts.sample_rate, device=device(args.output_device))
    mic = Microphone(settings.sample_rate, settings.frame_samples, device=device(args.input_device))
    loop = VoiceLoop(
        settings=settings,
        wake=wake,
        vad=vad,
        stt=stt,
        tts=tts,
        speaker=speaker,
        on_turn=TurnLogger(models.REPO_ROOT / "logs" / "turns.jsonl", settings.budgets),
    )
    phrase = settings.wake_model.split("_v")[0].replace("_", " ").title()
    log.info('Ready. Say "%s" (barge-in: %s). Ctrl+C to quit.', phrase, settings.barge_in)
    try:
        await loop.run(mic.frames())
    finally:
        speaker.close()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s.%(msecs)03d %(message)s",
        datefmt="%H:%M:%S",
    )

    if args.list_devices:
        import sounddevice as sd

        print(sd.query_devices())
        return 0

    settings = build_settings(args)
    missing = models.missing_files(settings.wake_model)
    if missing:
        names = ", ".join(p.name for p in missing)
        print(f"Missing model files: {names}\nRun: uv run python scripts/download_models.py")
        return 1

    try:
        if args.say:
            asyncio.run(say(settings, args.say, device(args.output_device)))
        else:
            asyncio.run(run_voice_loop(settings, args))
    except KeyboardInterrupt:
        print("\nBye.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
