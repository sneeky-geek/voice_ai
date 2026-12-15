"""End-to-end voice loop test on real models, no microphone: uv run python evals/e2e_synthetic.py

For each eval case, Kokoro speaks "<wake phrase>. <command>" and the audio is fed
to the real VoiceLoop (openWakeWord, Silero VAD, Parakeet, Kokoro) in real time,
80 ms per frame, exactly as the microphone would deliver it. Reports whether the
wake word fired, what was heard, and per-stage latency.

Synthetic speech is cleaner than a real room, so treat these numbers as a best case.
"""

from __future__ import annotations

import argparse
import asyncio
import time

import numpy as np
from scipy.signal import resample_poly  # type: ignore[import-untyped]

from tommy import models
from tommy.app import make_stt, make_tts
from tommy.audio import AudioFrame
from tommy.config import Settings
from tommy.eval.metrics import percentile, wer
from tommy.pipeline import TurnRecord, VoiceLoop
from tommy.vad.silero import SileroVAD
from tommy.wakeword.openwakeword_detector import OpenWakeWordDetector


class TimingSpeaker:
    """Stands in for the speaker: 'plays' instantly and records when audio arrived."""

    sample_rate = 24_000

    def __init__(self) -> None:
        self._first: int | None = None

    def play(self, audio: AudioFrame) -> None:
        if self._first is None:
            self._first = time.perf_counter_ns()

    def stop_now(self) -> None:
        pass

    def take_first_played_ns(self) -> int | None:
        ts, self._first = self._first, None
        return ts

    async def wait_until_done(self) -> None:
        pass


def silence(seconds: float) -> AudioFrame:
    return np.zeros(int(16_000 * seconds), dtype=np.int16)


async def run(
    limit: int, wake_phrase: str, turn: str = "smart", conversation: bool = False
) -> None:
    # Conversation: wake word before the first command only; the rest are follow-ups.
    window = Settings().followup_window_ms if conversation else 0
    settings = Settings(earcon=False, turn_detection=turn, followup_window_ms=window)
    tts = make_tts(settings)
    stt = make_stt(settings)
    stt.warm_up()
    tts.warm_up()

    def say_16k(text: str) -> AudioFrame:
        audio = resample_poly(tts.speak_sentence(text).astype(np.float32), 2, 3)
        result: AudioFrame = audio.astype(np.int16)
        return result

    from tommy.eval.cases import load_cases

    cases = load_cases()[:limit]
    turn_model = None
    if settings.turn_detection == "smart":
        from tommy.vad.smart_turn import SmartTurn

        turn_model = SmartTurn(models.SMART_TURN)
        turn_model.warm_up()
    turns: list[TurnRecord] = []
    loop = VoiceLoop(
        settings=settings,
        wake=OpenWakeWordDetector(
            models.wake_model_path(settings.wake_model),
            melspec_path=models.OWW_MELSPEC,
            embedding_path=models.OWW_EMBEDDING,
            threshold=settings.wake_threshold,
        ),
        vad=SileroVAD(models.SILERO_VAD),
        stt=stt,
        tts=tts,
        speaker=TimingSpeaker(),
        turn_model=turn_model,
        on_turn=turns.append,
    )

    frame_n = settings.frame_samples
    for n, case in enumerate(cases):
        wake = [say_16k(f"{wake_phrase}."), silence(0.15)] if n == 0 or not conversation else []
        audio = np.concatenate([silence(1.0), *wake, say_16k(case.text), silence(2.5)])
        before = len(turns)
        for i in range(0, len(audio) - frame_n + 1, frame_n):
            loop.process_frame(audio[i : i + frame_n], time.perf_counter_ns())
            await asyncio.sleep(settings.frame_ms / 1000)  # real-time pacing
        for _ in range(100):  # let the reply finish
            if len(turns) > before:
                break
            await asyncio.sleep(0.05)
        heard = turns[-1].transcript if len(turns) > before else "<wake word missed>"
        print(f"  {case.id:8} {case.text!r:52} → {heard!r}")

    ok = [t for t in turns if t.outcome == "ok"]
    print(f"\nWake word fired: {len(turns)}/{len(cases)}   turns completed: {len(ok)}")
    pairs = [(c.text, t.transcript) for c, t in zip(cases, ok, strict=False)]
    print(f"Word error rate: {wer(pairs):.1%}")
    for span in ("end_of_turn", "stt", "tts_first_audio_echo", "e2e_echo"):
        values = [
            r.duration_ms for t in ok for r in t.trace.check(settings.budgets) if r.name == span
        ]
        budget = next(b.budget_ms for b in settings.budgets if b.name == span)
        print(
            f"  {span:22} p50 {percentile(values, 50):6.0f} ms   "
            f"p95 {percentile(values, 95):6.0f} ms   budget {budget:.0f} ms"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=12)
    parser.add_argument("--wake-phrase", default="Hey Jarvis")
    parser.add_argument("--turn", choices=["smart", "silence"], default="smart")
    parser.add_argument("--conversation", action="store_true",
                        help="wake word once, then every command as a follow-up")  # fmt: skip
    args = parser.parse_args()
    asyncio.run(run(args.limit, args.wake_phrase, args.turn, args.conversation))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
