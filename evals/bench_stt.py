"""Benchmark speech-to-text accuracy and latency: uv run python evals/bench_stt.py

Audio source per case:
  - your recording at evals/audio/<id>.wav, if it exists (best: real voice, real mic)
  - otherwise Kokoro speaks the command (synthetic; useful before you have recordings)

Reports word error rate and p50/p95 transcription latency for each backend, and
Kokoro's time to synthesize a short reply. Results are appended to logs/bench_stt.jsonl.
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly  # type: ignore[import-untyped]

from tommy import models
from tommy.app import make_stt, make_tts
from tommy.audio import AudioFrame
from tommy.config import Settings, SttBackend
from tommy.eval.cases import EvalCase, load_cases
from tommy.eval.metrics import percentile, wer

Say = Callable[[str], AudioFrame]


@dataclass
class Result:
    wer: float
    p50_ms: float
    p95_ms: float
    misses: list[tuple[str, str]]


def load_audio(case: EvalCase, tts_say: Say) -> tuple[AudioFrame, str]:
    if case.has_audio:
        audio, rate = sf.read(case.audio_path, dtype="int16")
        assert rate == 16_000, f"{case.audio_path} must be 16 kHz"
        return audio, "recorded"
    speech_24k = tts_say(case.text)
    speech_16k = resample_poly(speech_24k.astype(np.float32), 2, 3).astype(np.int16)
    return speech_16k, "synthetic"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backends", nargs="+", default=["parakeet", "whisper"])
    parser.add_argument("--limit", type=int, help="only the first N cases")
    args = parser.parse_args()

    cases = load_cases()[: args.limit]
    tts = make_tts(Settings())
    tts.warm_up()

    # Text-to-speech latency for a typical short reply.
    tts_ms: list[float] = []
    for _ in range(5):
        start = time.perf_counter()
        tts.speak_sentence("Playing Blinding Lights by The Weeknd.")
        tts_ms.append((time.perf_counter() - start) * 1000)

    print(f"Preparing audio for {len(cases)} cases…")
    clips = [load_audio(c, tts.speak_sentence) for c in cases]
    sources = {s for _, s in clips}

    results: dict[str, Result] = {}
    for backend in args.backends:
        backend_name: SttBackend = backend
        stt = make_stt(Settings(stt_backend=backend_name))
        stt.warm_up()
        pairs: list[tuple[str, str]] = []
        latencies: list[float] = []
        for case, (audio, _) in zip(cases, clips, strict=True):
            start = time.perf_counter()
            text = stt.transcribe(audio).text
            latencies.append((time.perf_counter() - start) * 1000)
            pairs.append((case.text, text))
        misses = [(r, h) for r, h in pairs if wer([(r, h)]) > 0]
        results[backend] = Result(
            wer=round(wer(pairs), 4),
            p50_ms=round(percentile(latencies, 50), 1),
            p95_ms=round(percentile(latencies, 95), 1),
            misses=misses[:15],
        )

    print(f"\nAudio: {', '.join(sorted(sources))}  ({len(cases)} cases)")
    print(f"Kokoro TTS, one sentence: p50 {percentile(tts_ms, 50):.0f} ms\n")
    print(f"{'backend':<10} {'WER':>7} {'p50':>9} {'p95':>9}")
    for name, r in results.items():
        print(f"{name:<10} {r.wer:>7.1%} {r.p50_ms:>7.0f}ms {r.p95_ms:>7.0f}ms")
    for name, r in results.items():
        if r.misses:
            print(f"\n{name} mistakes (reference → heard):")
            for ref, hyp in r.misses:
                print(f"  {ref!r} → {hyp!r}")

    out = models.REPO_ROOT / "logs" / "bench_stt.jsonl"
    out.parent.mkdir(exist_ok=True)
    with out.open("a") as f:
        f.write(
            json.dumps(
                {
                    "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                    "audio": sorted(sources),
                    "cases": len(cases),
                    "tts_p50_ms": round(percentile(tts_ms, 50), 1),
                    **{
                        name: {k: v for k, v in asdict(r).items() if k != "misses"}
                        for name, r in results.items()
                    },
                }
            )
            + "\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
