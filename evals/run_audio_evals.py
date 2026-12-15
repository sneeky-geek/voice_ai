"""Audio eval: every command, spoken, in noise, through Tommy's real ears and brain.

    uv run python evals/run_audio_evals.py              # all commands x clean/noise/babble
    uv run python evals/run_audio_evals.py --check      # fail if worse than the baseline
    uv run python evals/run_audio_evals.py --save-baseline
    uv run python evals/run_audio_evals.py --limit 10 --conditions clean --no-llm  # quick

For each command (travel skipped until Phase 4) and each condition:
1. Audio: your recording (evals/audio/<id>.wav) if you've made one, otherwise Kokoro
   speaking it in a rotating voice and speed. Padded with silence, then mixed with
   the condition's noise.
2. End of turn: fed frame by frame through Silero VAD + Smart Turn exactly as the
   live loop does, to measure when Tommy decides you've finished, and whether it cut
   you off or missed you.
3. Speech-to-text (Parakeet) on the audio up to that point; word error rate.
4. The brain (fast path, then the local LLM) in dry-run mode: was the action right?
5. Text-to-speech of the first sentence of the reply, for time to first audio.

Writes logs/evals/audio-<time>.{json,md} and evals/reports/latest.md (per-skill report).
Needs the Ollama app running for the LLM path (or pass --no-llm).
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
import time
from dataclasses import asdict

import numpy as np

from tommy import models
from tommy.app import make_brain, make_stt, make_tts
from tommy.config import Settings
from tommy.eval import audio as A
from tommy.eval.cases import REPO_ROOT, EvalCase, load_cases
from tommy.eval.metrics import word_errors
from tommy.eval.report import AudioResult, regressions, render_markdown, summarize
from tommy.eval.scoring import Prediction, predict_from_turn, score
from tommy.router import route
from tommy.skills.base import SkillContext
from tommy.telemetry.trace import Stage, TurnTrace
from tommy.tts.sentences import SentenceBuffer
from tommy.vad.endpointer import Endpointer, EndpointKind
from tommy.vad.level_gate import LevelGate, frame_db, speech_span
from tommy.vad.silero import SileroVAD
from tommy.vad.smart_turn import SmartTurn
from tommy.vad.turn_text import sounds_unfinished

RESULTS_DIR = REPO_ROOT / "logs" / "evals"
BASELINE = REPO_ROOT / "evals" / "baselines" / "audio.json"
LATEST_REPORT = REPO_ROOT / "evals" / "reports" / "latest.md"
FRAME_MS = 80


def _ms(trace: TurnTrace, start: Stage, end: Stage) -> float | None:
    a, b = trace.marks_ns.get(start), trace.marks_ns.get(end)
    return (b - a) / 1e6 if a is not None and b is not None else None


class Harness:
    def __init__(self, settings: Settings, use_llm: bool) -> None:
        self.s = settings
        self.use_llm = use_llm
        print("Loading models…")
        self.vad = SileroVAD(models.SILERO_VAD)
        self.smart = SmartTurn(models.SMART_TURN)
        self.smart.warm_up()
        self.stt = make_stt(settings)
        self.stt.warm_up()
        self.tts = make_tts(settings)
        self.tts.warm_up()
        self.speech = A.SyntheticSpeech(self.tts.speak_sentence, RESULTS_DIR / "tts_cache")
        self.babble = self.speech.babble()

    # ------------------------------------------------------------------ end of turn

    def endpoint(self, audio: A.Float, speech_end_ms: float) -> dict[str, object]:
        """Run VAD + Smart Turn + speech-to-text over the audio as the live loop would,
        including the word check: a transcript ending on an unfinished word ("for",
        "the") sends Tommy back to listening for the rest."""
        n = self.s.frame_samples
        frames = [A.to_int16(audio[i : i + n]) for i in range(0, len(audio) - n + 1, n)]
        buf: list[np.ndarray] = []
        check_ms: list[float] = []

        def turn_complete() -> float:
            t0 = time.perf_counter()
            p = self.smart.complete_probability(np.concatenate(buf))
            check_ms.append((time.perf_counter() - t0) * 1000)
            return p

        ep = Endpointer(
            frame_ms=FRAME_MS,
            threshold=self.s.vad_threshold,
            no_speech_timeout_ms=self.s.no_speech_timeout_ms,
            max_utterance_ms=self.s.max_utterance_ms,
            turn_complete=turn_complete,
            complete_threshold=self.s.turn_complete_threshold,
            pause_ms=self.s.turn_pause_ms,
            recheck_ms=self.s.turn_recheck_ms,
            max_silence_ms=self.s.turn_max_silence_ms,
        )
        self.vad.reset()
        gate = LevelGate(self.s.vad_level_gate_db, self.s.vad_threshold)
        levels: list[float] = []
        raw: list[float] = []
        holds, text, stt_ms = 0, "", 0.0
        for k, f in enumerate(frames):
            buf.append(f)
            raw.append(self.vad.speech_prob(f))
            levels.append(frame_db(f))
            ev = ep.update(gate.gate(f, raw[-1]), k * FRAME_MS * 1_000_000)
            if ev is None or ev.kind is EndpointKind.SPEECH_STARTED:
                continue
            if ev.kind is EndpointKind.NO_SPEECH:
                return {"missed": True, "audio": None}
            end_ms = (k + 1) * FRAME_MS
            last_ms = (ev.last_speech_ns or 0) / 1e6 + FRAME_MS
            span = speech_span(levels, raw, range_db=self.s.vad_level_gate_db,
                               threshold=self.s.vad_threshold)  # fmt: skip
            clip = np.concatenate(buf[slice(*span)])
            if ep.end_reason != "hold_timeout" or not text:  # quiet after a hold: same words
                t0 = time.perf_counter()
                text = self.stt.transcribe(clip).text
                stt_ms = (time.perf_counter() - t0) * 1000
            if (not ev.truncated and ep.end_reason != "hold_timeout"
                    and holds < self.s.turn_max_holds and sounds_unfinished(text)):  # fmt: skip
                holds += 1
                ep.hold(self.s.turn_hold_ms)
                continue
            return {
                "missed": False,
                "audio": clip,
                "text": text,
                "stt_ms": stt_ms,
                "holds": holds,
                "eot_ms": end_ms - last_ms + (check_ms[-1] if check_ms else 0.0),
                "cut_off": end_ms < speech_end_ms - FRAME_MS,
            }
        # The audio ran out before Tommy decided: treat the end of the clip as the decision.
        rest = np.concatenate(buf) if ep.in_speech else None
        return {
            "missed": not ep.in_speech,
            "audio": rest,
            "text": self.stt.transcribe(rest).text if rest is not None else "",
            "stt_ms": stt_ms,
            "holds": holds,
            "eot_ms": len(frames) * FRAME_MS - speech_end_ms,
            "cut_off": False,
        }

    # ------------------------------------------------------------------ one command

    async def run_case(self, case: EvalCase, index: int, condition: A.Condition) -> AudioResult:
        if case.has_audio:
            speech, source = A.load_recording(case.audio_path), "recorded"
        else:
            voice, speed = A.voice_for(index)
            speech, source = self.speech.say(case.text, voice, speed), f"synthetic:{voice}@{speed}"
        voiced = np.nonzero(np.abs(speech) > 0.01)[0]
        lead_s = 0.4
        speech_end_ms = (lead_s * A.SAMPLE_RATE + (voiced[-1] if len(voiced) else 0)) / 16
        seed = int(hashlib.sha1(f"{case.id}{condition.name}".encode()).hexdigest()[:8], 16)
        audio = A.apply(A.pad(speech, lead_s), condition, np.random.default_rng(seed), self.babble)

        r = AudioResult(
            id=case.id,
            text=case.text,
            expected=case.intent.value,
            condition=condition.name,
            source=source,
        )
        ep = self.endpoint(audio, speech_end_ms)
        if ep["missed"] or ep["audio"] is None:
            r.missed = True
            r.ref_words = len(case.text.split())
            r.word_errors = r.ref_words
            return r
        r.eot_ms = float(ep["eot_ms"])  # type: ignore[arg-type]
        r.cut_off = bool(ep["cut_off"])

        r.heard = str(ep["text"])
        r.stt_ms = float(ep["stt_ms"])  # type: ignore[arg-type]
        r.word_errors, r.ref_words = word_errors(case.text, r.heard)

        if not self.use_llm and route(r.heard) is None:
            r.path = "llm"
            r.reply = "(skipped: --no-llm)"
            return r
        await self.think(case, r)
        return r

    async def think(self, case: EvalCase, r: AudioResult) -> None:
        ctx = SkillContext(dry_run=True)
        brain = make_brain(self.s, ctx)  # fresh conversation for each command
        trace = TurnTrace()
        trace.mark(Stage.STT_FINAL)
        first_chunk_ns: int | None = None
        async for chunk in brain.respond(r.heard, trace):
            first_chunk_ns = first_chunk_ns or time.perf_counter_ns()
            r.reply += chunk
        r.path = trace.path.value if trace.path.value in ("fast", "llm") else "none"
        r.action_ms = _ms(trace, Stage.STT_FINAL, Stage.ACTION_STARTED) or _ms(
            trace, Stage.STT_FINAL, Stage.LLM_FIRST_TOKEN
        )
        pred: Prediction = predict_from_turn([(c.intent, c.args) for c in ctx.calls], r.reply)
        r.got = pred.intent.value if pred.intent else None
        r.got_args = dict(pred.args)
        r.correct = score(case, pred)

        sentences = SentenceBuffer().push(r.reply + " ") or [r.reply]
        if first_chunk_ns is not None and sentences[0].strip():
            t0 = time.perf_counter()
            self.tts.speak_sentence(sentences[0])
            tts_ms = (time.perf_counter() - t0) * 1000
            r.first_audio_ms = (first_chunk_ns - trace.marks_ns[Stage.STT_FINAL]) / 1e6 + tts_ms


async def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--conditions", default="clean,noise,babble")
    p.add_argument("--limit", type=int, help="first N commands only")
    p.add_argument("--only", help="comma-separated case ids")
    p.add_argument("--no-llm", action="store_true", help="skip commands that need the LLM")
    p.add_argument("--local-model", help="Ollama model (default from settings)")
    p.add_argument("--check", action="store_true", help="exit 1 if worse than the baseline")
    p.add_argument("--save-baseline", action="store_true", help="make this run the baseline")
    a = p.parse_args()

    settings = Settings()
    if a.local_model:
        settings = settings.model_copy(update={"local_model": a.local_model})
    cases = [c for c in load_cases() if not c.intent.value.startswith("travel.")]
    if a.only:
        cases = [c for c in cases if c.id in set(a.only.split(","))]
    cases = cases[: a.limit] if a.limit else cases
    conditions = [A.CONDITIONS[c] for c in a.conditions.split(",")]

    h = Harness(settings, use_llm=not a.no_llm)
    if not a.no_llm:
        await make_brain(settings, SkillContext(dry_run=True)).warm_up()
    recorded = sum(c.has_audio for c in cases)
    print(
        f"{len(cases)} commands x {len(conditions)} conditions "
        f"({recorded} recorded by you, {len(cases) - recorded} synthetic)\n"
    )

    results: list[AudioResult] = []
    for cond in conditions:
        for i, case in enumerate(cases):
            r = await h.run_case(case, i, cond)
            results.append(r)
            mark = "✓" if r.correct else ("·" if r.reply.startswith("(skipped") else "✗")
            print(f"{mark} {cond.name:6} {case.id:8} {r.path:4} {case.text!r:45} → {r.heard!r}")

    scored = [r for r in results if not r.reply.startswith("(skipped")]
    summary = summarize(scored)
    meta = {
        "when": time.strftime("%Y-%m-%d %H:%M %Z"),
        "brain": "fast path only" if a.no_llm else f"{settings.local_model} via Ollama",
        "stt": settings.stt_backend,
        "turn": settings.turn_detection,
        "commands": len(cases),
        "recorded": recorded,
        "conditions": a.conditions,
    }
    wrong = [r for r in scored if not r.correct]
    report = render_markdown(summary, meta, wrong)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    record = {"meta": meta, "summary": summary, "results": [asdict(r) for r in results]}
    (RESULTS_DIR / f"audio-{stamp}.json").write_text(json.dumps(record, indent=2))
    (RESULTS_DIR / f"audio-{stamp}.md").write_text(report)
    full_run = not (a.limit or a.only or a.no_llm) and a.conditions == "clean,noise,babble"
    if full_run:
        LATEST_REPORT.parent.mkdir(parents=True, exist_ok=True)
        LATEST_REPORT.write_text(report)
    print("\n" + report)

    if a.save_baseline:
        if not full_run:
            print(
                "Not saving a baseline from a partial run (--limit/--only/--no-llm/--conditions)."
            )
            return 1
        BASELINE.parent.mkdir(parents=True, exist_ok=True)
        BASELINE.write_text(json.dumps({"meta": meta, "summary": summary}, indent=2) + "\n")
        print(f"Saved baseline {BASELINE.relative_to(REPO_ROOT)}")
    if a.check:
        baseline = json.loads(BASELINE.read_text())["summary"]
        problems = regressions(summary, baseline)
        print("\nRegression check:", "passed" if not problems else "FAILED")
        for problem in problems:
            print(f"  - {problem}")
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
