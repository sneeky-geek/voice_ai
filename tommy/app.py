"""Command-line entry point.

uv run tommy                       # start the voice loop
uv run tommy --text                # type commands instead of speaking (tests the brain)
uv run tommy --text --dry-run      # ...without actually doing anything
uv run tommy --echo                # Phase 1 mode: repeat what was heard
uv run tommy --stt parakeet        # faster speech-to-text (Whisper is the default)
uv run tommy --barge-in speech     # interrupt by just talking (use headphones)
uv run tommy --say "Hello there"   # speak a sentence and exit
uv run tommy --orb-demo            # preview the on-screen orb (no microphone)
uv run tommy --list-devices        # show microphones and speakers
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable
from typing import TYPE_CHECKING, get_args

from tommy import __version__, models, timers
from tommy.config import BargeInMode, Settings, SttBackend
from tommy.notes import NoteStore
from tommy.stt import SpeechToText
from tommy.telemetry.trace import SpanBudget, SpanResult, Stage, TurnTrace

if TYPE_CHECKING:
    from tommy.brain import Brain
    from tommy.skills.base import SkillContext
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
    p.add_argument("--turn", choices=["smart", "silence"], help="how Tommy detects you're done")
    p.add_argument("--silence-ms", type=int, help="silence that ends your turn (--turn silence)")
    p.add_argument("--no-earcon", action="store_true", help="no beep on wake word")
    p.add_argument("--no-orb", action="store_true", help="don't show the on-screen orb")
    p.add_argument("--orb-demo", action="store_true", help="preview the on-screen orb and exit")
    p.add_argument("--no-conversation", action="store_true",
                   help="wake word before every command (no follow-ups)")  # fmt: skip
    p.add_argument("--followup-s", type=float, help="seconds to wait for a follow-up (default 8)")
    p.add_argument("--save-audio", action="store_true", help="keep turn audio for evals/triage.py")
    p.add_argument("--input-device", help="microphone name or index")
    p.add_argument("--output-device", help="speaker name or index")
    p.add_argument("--say", metavar="TEXT", help="speak TEXT and exit")
    p.add_argument("--list-devices", action="store_true", help="list audio devices and exit")
    p.add_argument("--text", action="store_true", help="type commands instead of speaking")
    p.add_argument("--spotify-login", action="store_true", help="connect Tommy to your Spotify")
    p.add_argument("--dry-run", action="store_true", help="decide actions but don't run them")
    p.add_argument("--echo", action="store_true", help="repeat what was heard (no brain)")
    p.add_argument("--llm", choices=["local", "tuned", "claude"],
                   help="local model (free), our fine-tuned one (free), or Claude")  # fmt: skip
    p.add_argument("--local-model", help="Ollama model for --llm local, e.g. qwen3.5:4b")
    p.add_argument("--model", help="Claude model, e.g. claude-opus-5-5, claude-haiku-5-5")
    p.add_argument("--effort", choices=["low", "medium", "high"], help="Claude effort level")
    p.add_argument("--fast", action="store_true", help="Claude fast mode (2x price)")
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
        "turn_detection": args.turn or ("silence" if args.silence_ms else None),
        "earcon": False if args.no_earcon else None,
        "orb": False if args.no_orb else None,
        "save_turn_audio": True if args.save_audio else None,
        "followup_window_ms": 0
        if args.no_conversation
        else (int(args.followup_s * 1000) if args.followup_s else None),
        "llm_backend": args.llm,
        "local_model": args.local_model,
        "llm_model": args.model,
        "llm_effort": args.effort,
        "llm_fast_mode": True if args.fast else None,
    }
    return Settings(**{k: v for k, v in overrides.items() if v is not None})


def device(value: str | None) -> int | str | None:
    return int(value) if value is not None and value.isdigit() else value


def make_stt(settings: Settings, hints: Callable[[], str] | None = None) -> SpeechToText:
    """``hints``: words to expect right now (Whisper only; Parakeet can't take a prompt)."""
    if settings.stt_backend == "whisper":
        from tommy.stt.whisper import WhisperSTT

        return WhisperSTT(settings.whisper_repo, hints=hints)
    from tommy.stt.parakeet import ParakeetSTT

    return ParakeetSTT(settings.parakeet_repo)


def make_tts(settings: Settings) -> KokoroTTS:
    from tommy.tts.kokoro import KokoroTTS

    return KokoroTTS(models.KOKORO_REPO, voice=settings.tts_voice, speed=settings.tts_speed)


def make_brain(settings: Settings, ctx: SkillContext) -> Brain:
    from tommy.brain import Brain, LanguageModel
    from tommy.skills import default_registry

    registry = default_registry()
    llm: LanguageModel
    if settings.llm_backend == "local":
        from tommy.brain.local import LocalBrain

        llm = LocalBrain(
            registry,
            ctx,
            model=settings.local_model,
            host=settings.ollama_host,
            conversation_timeout_s=settings.conversation_timeout_s,
        )
    elif settings.llm_backend == "tuned":
        from tommy.brain.tuned import TunedBrain, ollama_generate

        llm = TunedBrain(
            registry,
            ctx,
            ollama_generate(settings.tuned_model, settings.ollama_host),
            conversation_timeout_s=settings.conversation_timeout_s,
        )
    else:
        from tommy.brain.llm import ClaudeBrain

        llm = ClaudeBrain(
            registry,
            ctx,
            model=settings.llm_model,
            effort=settings.llm_effort,
            fast_mode=settings.llm_fast_mode,
            conversation_timeout_s=settings.conversation_timeout_s,
        )
    return Brain(registry, ctx, llm)


def brain_label(settings: Settings) -> str:
    if settings.llm_backend == "local":
        return f"{settings.local_model} via Ollama"
    if settings.llm_backend == "tuned":
        return f"{settings.tuned_model} via Ollama"
    return f"{settings.llm_model}, effort {settings.llm_effort}"


async def warm_up_brain(brain: Brain) -> None:
    """Load the local model before the first command; ignore failures (reported later)."""
    try:
        await brain.warm_up()
    except Exception as e:
        log.warning("Couldn't load the language model yet: %s", e)


async def text_mode(settings: Settings, dry_run: bool) -> None:
    """Type commands; Tommy's reply is printed (not spoken). Real actions unless --dry-run."""
    from tommy.skills.base import SkillContext

    ctx = SkillContext(
        announce=lambda text: print(f"\ntommy> {text}"),
        dry_run=dry_run,
        notes=NoteStore(None if dry_run else settings.notes_path),
    )
    brain = make_brain(settings, ctx)
    await warm_up_brain(brain)
    if not dry_run:
        timers.restore(ctx)
    print(f"Tommy text mode ({brain_label(settings)})"
          f"{' [dry run]' if dry_run else ''}. Empty line to quit.")  # fmt: skip
    while True:
        line = (await asyncio.to_thread(input, "you> ")).strip()
        if not line:
            await ctx.finish_background()
            return
        trace = TurnTrace()
        trace.mark(Stage.STT_FINAL)
        ctx.calls.clear()
        print("tommy> ", end="", flush=True)
        async for chunk in brain.respond(line, trace):
            print(chunk, end="", flush=True)
        timings = [f"{r.name}={r.duration_ms:.0f}ms" for r in _text_spans(trace)]
        calls = ", ".join(f"{c.intent.value}{c.args}" for c in ctx.calls) or "none"
        print(f"\n   [{trace.path.value}] actions: {calls}  {' '.join(timings)}")


_TEXT_SPANS = (
    SpanBudget(name="route", start=Stage.STT_FINAL, end=Stage.ROUTED, budget_ms=10),
    SpanBudget(name="first_token", start=Stage.ROUTED, end=Stage.LLM_FIRST_TOKEN, budget_ms=500),
    SpanBudget(name="action", start=Stage.STT_FINAL, end=Stage.ACTION_STARTED, budget_ms=500),
)


def _text_spans(trace: TurnTrace) -> list[SpanResult]:
    return trace.check(_TEXT_SPANS)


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
    from tommy.pipeline import VoiceLoop, echo_responder
    from tommy.skills.base import SkillContext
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
    turn_model = None
    if settings.turn_detection == "smart":
        from tommy.vad.smart_turn import SmartTurn

        turn_model = SmartTurn(models.SMART_TURN)
        timed("warm up Smart Turn", turn_model.warm_up)
    ctx = SkillContext(
        dry_run=args.dry_run, notes=NoteStore(None if args.dry_run else settings.notes_path)
    )
    from tommy.session import stt_hints

    stt = make_stt(settings, hints=lambda: stt_hints(ctx))
    tts = make_tts(settings)
    timed(f"warm up STT ({stt.name})", stt.warm_up)
    timed("warm up TTS (kokoro)", tts.warm_up)

    speaker = Speaker(tts.sample_rate, device=device(args.output_device))
    mic = Microphone(settings.sample_rate, settings.frame_samples, device=device(args.input_device))
    if args.echo:
        responder = echo_responder
    else:
        brain = make_brain(settings, ctx)
        t0 = time.perf_counter()
        await warm_up_brain(brain)
        log.info(
            "warm up brain (%s): %.0f ms", brain_label(settings), (time.perf_counter() - t0) * 1000
        )
        responder = brain.respond
    from tommy.conversation import PlaybackWatch, spotify_now
    from tommy.ducking import MusicDucker

    ducker = None
    if 0 < settings.duck_music_percent < 100 and not args.dry_run:
        ducker = MusicDucker(settings.duck_music_percent)
    loop = VoiceLoop(
        ducker=ducker,
        started_playback=PlaybackWatch(ctx, music_now=spotify_now),
        dictating=lambda: ctx.taking_notes is not None and ctx.taking_notes.active,
        turn_model=turn_model,
        settings=settings,
        wake=wake,
        vad=vad,
        stt=stt,
        tts=tts,
        speaker=speaker,
        responder=responder,
        on_turn=TurnLogger(
            models.REPO_ROOT / "logs" / "turns.jsonl",
            settings.budgets,
            audio_dir=models.REPO_ROOT / "logs" / "turn_audio"
            if settings.save_turn_audio
            else None,
            sample_rate=settings.sample_rate,
        ),
    )
    ctx.announce = loop.announce
    if not args.dry_run:
        timers.restore(ctx)  # timers that were running when Tommy last quit
    phrase = settings.wake_model.split("_v")[0].replace("_", " ").title()
    log.info('Ready. Say "%s" (barge-in: %s). Ctrl+C to quit.', phrase, settings.barge_in)
    overlay = None
    if settings.orb:
        from tommy.ui.overlay import Overlay, voice_loop_sampler

        events = asyncio.get_running_loop()

        def clicked() -> None:  # runs on the orb's thread
            events.call_soon_threadsafe(loop.tap)

        overlay = Overlay(voice_loop_sampler(loop, speaker), on_click=clicked)
        overlay.start()
    try:
        await loop.run(mic.frames())
    finally:
        if ducker is not None:  # never leave the music turned down
            ducker.restore()
            await ducker.settle()
        if overlay:
            overlay.close()
        speaker.close()


def spotify_login() -> int:
    from tommy.secrets import get_secret
    from tommy.skills import spotify

    client_id = get_secret(spotify.CLIENT_ID_KEY)
    if not client_id:
        print(
            "First create a Spotify app and save its Client ID (see README, 'Spotify'):\n"
            "  security add-generic-password -U -s tommy -a spotify_client_id -w"
        )
        return 1
    spotify.login(client_id)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s.%(msecs)03d %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per Ollama request

    if args.list_devices:
        import sounddevice as sd

        print(sd.query_devices())
        return 0

    if args.spotify_login:
        return spotify_login()

    settings = build_settings(args)
    if args.text:
        try:
            asyncio.run(text_mode(settings, args.dry_run))
        except (KeyboardInterrupt, EOFError):
            print("\nBye.")
        return 0

    missing = models.missing_files(settings.wake_model)
    if missing:
        names = ", ".join(p.name for p in missing)
        print(f"Missing model files: {names}\nRun: uv run python scripts/download_models.py")
        return 1

    try:
        if args.orb_demo:
            from tommy.ui.demo import run_demo

            asyncio.run(run_demo(make_tts(settings), device(args.output_device)))
        elif args.say:
            asyncio.run(say(settings, args.say, device(args.output_device)))
        else:
            asyncio.run(run_voice_loop(settings, args))
    except KeyboardInterrupt:
        print("\nBye.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
