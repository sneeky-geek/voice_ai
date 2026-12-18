"""Run the command eval set through Tommy's brain and score it. No action is taken (dry run).

    uv run python evals/run_evals.py --no-llm      # fast-path router only: free, ~1 s
    uv run python evals/run_evals.py --no-llm --check  # CI gate: fail on a router regression
    uv run python evals/run_evals.py               # router + Claude: billed API calls

How a case is scored:
- The first skill Tommy calls is its prediction (intent + arguments).
- No skill call: a reply ending in "?" counts as assistant.clarify, anything else as
  assistant.answer. Those two intents are scored on intent only.
- travel.* cases are skipped until Phase 4 adds the booking skills.

Each run is saved to logs/evals/<timestamp>.json so runs can be compared.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any

from tommy.app import make_brain
from tommy.config import Settings
from tommy.eval.cases import REPO_ROOT, EvalCase, load_cases
from tommy.eval.fixtures import use_fixed_apps
from tommy.eval.metrics import percentile
from tommy.eval.scoring import Prediction, predict_from_turn, score
from tommy.router import route
from tommy.skills.base import SkillContext
from tommy.telemetry.trace import Stage, TurnPath, TurnTrace

RESULTS_DIR = REPO_ROOT / "logs" / "evals"


@dataclass
class CaseResult:
    id: str
    text: str
    expected: str
    expected_args: dict[str, Any]
    got: str | None
    got_args: dict[str, Any]
    path: str
    correct: bool
    reply: str = ""
    first_token_ms: float | None = None
    action_ms: float | None = None
    total_ms: float = 0.0
    tags: list[str] = field(default_factory=list)


def _ms(trace: TurnTrace, start: Stage, end: Stage) -> float | None:
    a, b = trace.marks_ns.get(start), trace.marks_ns.get(end)
    return (b - a) / 1e6 if a is not None and b is not None else None


def router_only(case: EvalCase) -> CaseResult:
    t0 = time.perf_counter()
    r = route(case.text)
    ms = (time.perf_counter() - t0) * 1000
    pred = Prediction(r.intent, r.args) if r else Prediction(None, {})
    return CaseResult(
        id=case.id,
        text=case.text,
        expected=case.intent.value,
        expected_args=dict(case.args),
        got=r.intent.value if r else None,
        got_args=dict(r.args) if r else {},
        path="fast" if r else "deferred",
        correct=score(case, pred),
        total_ms=ms,
        tags=case.tags,
    )


async def full(case: EvalCase, settings: Settings) -> CaseResult:
    ctx = SkillContext(dry_run=True)
    brain = make_brain(settings, ctx)  # fresh conversation per case
    trace = TurnTrace()
    trace.mark(Stage.STT_FINAL)
    t0 = time.perf_counter()
    reply = "".join([c async for c in brain.respond(case.text, trace)])
    total = (time.perf_counter() - t0) * 1000
    pred = predict_from_turn([(c.intent, c.args) for c in ctx.calls], reply)
    return CaseResult(
        id=case.id,
        text=case.text,
        expected=case.intent.value,
        expected_args=dict(case.args),
        got=pred.intent.value if pred.intent else None,
        got_args=dict(pred.args),
        path="fast" if trace.path is TurnPath.FAST else "llm",
        correct=score(case, pred),
        reply=reply,
        first_token_ms=_ms(trace, Stage.ROUTED, Stage.LLM_FIRST_TOKEN),
        action_ms=_ms(trace, Stage.STT_FINAL, Stage.ACTION_STARTED),
        total_ms=total,
        tags=case.tags,
    )


def report(results: list[CaseResult], llm: bool) -> dict[str, Any]:
    n = len(results)
    fast = [r for r in results if r.path == "fast"]
    summary: dict[str, Any] = {
        "cases": n,
        "fast_path": len(fast),
        "fast_path_correct": sum(r.correct for r in fast),
    }
    print(f"\n{n} cases (travel.* skipped until Phase 4)")
    print(f"fast path: {len(fast)}/{n} handled, {summary['fast_path_correct']}/{len(fast)} correct")
    if llm:
        acc = sum(r.correct for r in results)
        llm_rs = [r for r in results if r.path == "llm"]
        ftt = [r.first_token_ms for r in llm_rs if r.first_token_ms is not None]
        act = [r.action_ms for r in llm_rs if r.action_ms is not None]
        summary |= {
            "accuracy": acc / n,
            "llm_cases": len(llm_rs),
            "llm_correct": sum(r.correct for r in llm_rs),
            "llm_first_token_p50_ms": percentile(ftt, 50),
            "llm_first_token_p95_ms": percentile(ftt, 95),
            "llm_action_p50_ms": percentile(act, 50),
            "llm_action_p95_ms": percentile(act, 95),
        }
        print(f"llm:       {summary['llm_correct']}/{len(llm_rs)} correct")
        print(f"overall:   {acc}/{n} correct ({acc / n:.1%})")
        print(
            f"llm first output   p50 {summary['llm_first_token_p50_ms']:.0f} ms, "
            f"p95 {summary['llm_first_token_p95_ms']:.0f} ms"
        )
        print(
            f"llm action         p50 {summary['llm_action_p50_ms']:.0f} ms, "
            f"p95 {summary['llm_action_p95_ms']:.0f} ms"
        )
    wrong = [r for r in results if not r.correct and (llm or r.path == "fast")]
    if wrong:
        print("\nwrong:")
        for r in wrong:
            print(
                f"  {r.id:8} {r.text!r}\n           expected {r.expected} {r.expected_args}"
                f"\n           got      {r.got} {r.got_args}  {r.reply[:80]!r}"
            )
    misses = Counter(r.expected for r in wrong)
    summary["wrong_by_intent"] = dict(misses)
    return summary


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--no-llm", action="store_true", help="router only (free)")
    p.add_argument("--only", help="comma-separated case ids")
    p.add_argument("--llm", choices=["local", "tuned", "claude"], help="default: local")
    p.add_argument("--local-model", help="Ollama model, e.g. qwen3.5:4b")
    p.add_argument("--model", help="Ollama or Claude model name")
    p.add_argument("--effort", choices=["low", "medium", "high"])
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--fixed-apps", action="store_true", help="fixed app list, not this Mac's")
    p.add_argument("--check", action="store_true", help="router only: fail if worse than baseline")
    p.add_argument("--save-baseline", action="store_true", help="router only: save as baseline")
    a = p.parse_args()
    if a.check or a.save_baseline:
        a.no_llm = a.fixed_apps = True
    if a.fixed_apps:
        use_fixed_apps()

    cases = [c for c in load_cases() if not c.intent.value.startswith("travel.")]
    if a.only:
        wanted = set(a.only.split(","))
        cases = [c for c in cases if c.id in wanted]

    settings = Settings()
    if a.llm:
        settings = settings.model_copy(update={"llm_backend": a.llm})
    if a.local_model:
        settings = settings.model_copy(update={"local_model": a.local_model})
    if a.model:
        key = {"local": "local_model", "tuned": "tuned_model"}.get(
            settings.llm_backend, "llm_model"
        )
        settings = settings.model_copy(update={key: a.model})
    if a.effort:
        settings = settings.model_copy(update={"llm_effort": a.effort})

    if a.no_llm:
        results = [router_only(c) for c in cases]
    else:
        # Load the model first so the first case isn't timed with the model load.
        await make_brain(settings, SkillContext(dry_run=True)).warm_up()
        sem = asyncio.Semaphore(a.concurrency)

        async def one(c: EvalCase) -> CaseResult:
            async with sem:
                r = await full(c, settings)
                print(f"{'✓' if r.correct else '✗'} {r.id:8} {r.path:4} {r.text}")
                return r

        results = list(await asyncio.gather(*(one(c) for c in cases)))

    summary = report(results, llm=not a.no_llm)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}{'-router' if a.no_llm else ''}.json"
    model = {"local": settings.local_model, "tuned": settings.tuned_model}.get(
        settings.llm_backend, settings.llm_model
    )
    meta = {"backend": settings.llm_backend, "model": model, "llm": not a.no_llm}
    out.write_text(
        json.dumps(
            {"meta": meta, "summary": summary, "results": [asdict(r) for r in results]}, indent=2
        )
    )
    print(f"\nsaved {out.relative_to(REPO_ROOT)}")

    if a.save_baseline:
        ROUTER_BASELINE.write_text(json.dumps(router_snapshot(results), indent=2) + "\n")
        print(f"baseline saved to {ROUTER_BASELINE.relative_to(REPO_ROOT)}")
    if a.check:
        problems = router_regressions(results, json.loads(ROUTER_BASELINE.read_text()))
        for problem in problems:
            print(f"REGRESSION: {problem}")
        print("router check:", "FAILED" if problems else "passed")
        sys.exit(1 if problems else 0)


ROUTER_BASELINE = REPO_ROOT / "evals" / "baselines" / "router.json"


def router_snapshot(results: list[CaseResult]) -> dict[str, Any]:
    """What the fast path handles and gets right, per case."""
    fast = [r for r in results if r.path == "fast"]
    return {
        "cases": len(results),
        "fast_path": len(fast),
        "fast_path_correct": sum(r.correct for r in fast),
        "handled": sorted(r.id for r in fast),
        "correct": sorted(r.id for r in fast if r.correct),
    }


def router_regressions(results: list[CaseResult], baseline: dict[str, Any]) -> list[str]:
    """Reasons the fast path got worse: a case it got right is now wrong or no longer
    handled, or it now answers a case wrongly (wrong is worse than passing to the LLM)."""
    now = router_snapshot(results)
    problems = [
        f"{cid}: fast path was right, now {'wrong' if cid in now['handled'] else 'not handled'}"
        for cid in sorted(set(baseline["correct"]) - set(now["correct"]))
    ]
    wrong_now = now["fast_path"] - now["fast_path_correct"]
    wrong_before = baseline["fast_path"] - baseline["fast_path_correct"]
    if wrong_now > wrong_before:
        bad = sorted(set(now["handled"]) - set(now["correct"]))
        problems.append(f"fast path wrong on {wrong_now} cases (baseline {wrong_before}): {bad}")
    return problems


if __name__ == "__main__":
    asyncio.run(main())
