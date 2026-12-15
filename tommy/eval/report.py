"""Turn per-command eval results into a summary, a Markdown report and a regression check.

Pure functions over plain data, so they're unit-tested without models.

"Task success" here means Tommy chose the right action with the right details (evals
run in dry-run mode, so nothing is executed). It is the same number as intent accuracy
until skills report their own outcome.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from tommy.eval.metrics import percentile


@dataclass
class AudioResult:
    id: str
    text: str  # what was said
    expected: str  # expected intent
    condition: str  # clean | noise | babble
    source: str  # synthetic:<voice>@<speed> | recorded
    heard: str = ""
    word_errors: int = 0
    ref_words: int = 0
    missed: bool = False  # no speech detected at all
    cut_off: bool = False  # the turn ended before the user finished speaking
    eot_ms: float | None = None  # end of speech -> turn detected
    stt_ms: float | None = None
    path: str = "none"  # fast | llm | none
    got: str | None = None
    got_args: dict[str, Any] = field(default_factory=dict)
    correct: bool = False
    action_ms: float | None = None  # transcript -> action starts (or first LLM output)
    first_audio_ms: float | None = None  # transcript -> Tommy's first audio
    reply: str = ""

    @property
    def to_action_ms(self) -> float | None:
        """End of speech -> action starts (the fast-path SLO)."""
        parts = (self.eot_ms, self.stt_ms, self.action_ms)
        return sum(p for p in parts if p is not None) if None not in parts else None

    @property
    def to_first_audio_ms(self) -> float | None:
        """End of speech -> first audio (the LLM-path SLO)."""
        parts = (self.eot_ms, self.stt_ms, self.first_audio_ms)
        return sum(p for p in parts if p is not None) if None not in parts else None


# PLAN.md section 2
SLOS = {
    "fast_to_action_p95_ms": ("Fast path: end of speech -> action starts, p95", 500, "max"),
    "llm_to_first_audio_p95_ms": ("LLM path: end of speech -> first audio, p95", 1200, "max"),
    "wer_clean": ("Word error rate, quiet room", 0.06, "max"),
    "accuracy": ("Intent accuracy / task success, all conditions", 0.95, "min"),
}


def _pct(values: Iterable[float | None], p: float) -> float | None:
    vals = [v for v in values if v is not None]
    return round(percentile(vals, p), 1) if vals else None


def _group(results: Sequence[AudioResult]) -> dict[str, Any]:
    n = len(results)
    words = sum(r.ref_words for r in results)
    return {
        "n": n,
        "accuracy": round(sum(r.correct for r in results) / n, 4) if n else None,
        "wer": round(sum(r.word_errors for r in results) / words, 4) if words else None,
        "missed": sum(r.missed for r in results),
        "cut_off": sum(r.cut_off for r in results),
        "eot_p50_ms": _pct((r.eot_ms for r in results), 50),
        "eot_p95_ms": _pct((r.eot_ms for r in results), 95),
        "stt_p50_ms": _pct((r.stt_ms for r in results), 50),
        "stt_p95_ms": _pct((r.stt_ms for r in results), 95),
        "to_action_p50_ms": _pct((r.to_action_ms for r in results), 50),
        "to_action_p95_ms": _pct((r.to_action_ms for r in results), 95),
    }


def summarize(results: Sequence[AudioResult]) -> dict[str, Any]:
    by_condition: dict[str, list[AudioResult]] = defaultdict(list)
    by_skill: dict[str, list[AudioResult]] = defaultdict(list)
    for r in results:
        by_condition[r.condition].append(r)
        by_skill[r.expected].append(r)
    fast = [r for r in results if r.path == "fast"]
    llm = [r for r in results if r.path == "llm"]
    overall = _group(results)
    slo_values = {
        "fast_to_action_p95_ms": _pct((r.to_action_ms for r in fast), 95),
        "llm_to_first_audio_p95_ms": _pct((r.to_first_audio_ms for r in llm), 95),
        "wer_clean": _group(by_condition.get("clean", [])).get("wer"),
        "accuracy": overall["accuracy"],
    }
    return {
        "overall": overall,
        "conditions": {k: _group(v) for k, v in sorted(by_condition.items())},
        "skills": {k: _group(v) for k, v in sorted(by_skill.items())},
        "paths": {
            "fast": {**_group(fast), "share": round(len(fast) / len(results), 3) if results else 0},
            "llm": {
                **_group(llm),
                "to_first_audio_p50_ms": _pct((r.to_first_audio_ms for r in llm), 50),
                "to_first_audio_p95_ms": _pct((r.to_first_audio_ms for r in llm), 95),
            },
        },
        "slos": {
            k: {"value": slo_values[k], "target": t, "met": _met(slo_values[k], t, kind)}
            for k, (_, t, kind) in SLOS.items()
        },
    }


def _met(value: float | None, target: float, kind: str) -> bool | None:
    if value is None:
        return None
    return value <= target if kind == "max" else value >= target


# ----------------------------------------------------------------------------- Markdown


def _fmt(v: Any, kind: str = "") -> str:
    if v is None:
        return "-"
    if kind == "%":
        return f"{v * 100:.1f}%"
    if kind == "ms":
        return f"{v:.0f}"
    return str(v)


def render_markdown(
    summary: dict[str, Any], meta: dict[str, Any], wrong: Sequence[AudioResult]
) -> str:
    out = [f"# Tommy eval report — {meta.get('when', '')}", ""]
    out.append(" · ".join(f"**{k}:** {v}" for k, v in meta.items() if k != "when"))
    out += [
        "",
        "## Targets (PLAN.md §2)",
        "",
        "| Target | Measured | Goal | Met |",
        "|---|---|---|---|",
    ]
    for key, (label, target, _) in SLOS.items():
        s = summary["slos"][key]
        kind = "%" if key in ("wer_clean", "accuracy") else "ms"
        goal = _fmt(target, kind)
        met = {True: "yes", False: "**no**", None: "-"}[s["met"]]
        out.append(f"| {label} | {_fmt(s['value'], kind)} | {goal} | {met} |")

    out += [
        "",
        "## By condition",
        "",
        "| Condition | Commands | Correct | WER | Missed | Cut off | End of turn p50/p95 ms "
        "| Speech-to-text p50/p95 ms |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, g in summary["conditions"].items():
        out.append(
            f"| {name} | {g['n']} | {_fmt(g['accuracy'], '%')} | {_fmt(g['wer'], '%')} "
            f"| {g['missed']} | {g['cut_off']} | {_fmt(g['eot_p50_ms'], 'ms')} / "
            f"{_fmt(g['eot_p95_ms'], 'ms')} | {_fmt(g['stt_p50_ms'], 'ms')} / "
            f"{_fmt(g['stt_p95_ms'], 'ms')} |"
        )

    paths = summary["paths"]
    out += [
        "",
        "## By path",
        "",
        "| Path | Share | Correct | End of speech → action p50/p95 ms "
        "| End of speech → first audio p50/p95 ms |",
        "|---|---|---|---|---|",
    ]
    f, llm = paths["fast"], paths["llm"]
    out.append(
        f"| fast (rules) | {_fmt(f['share'], '%')} | {_fmt(f['accuracy'], '%')} "
        f"| {_fmt(f['to_action_p50_ms'], 'ms')} / {_fmt(f['to_action_p95_ms'], 'ms')} | - |"
    )
    out.append(
        f"| llm | {_fmt(1 - f['share'] if f['share'] is not None else None, '%')} "
        f"| {_fmt(llm['accuracy'], '%')} | {_fmt(llm['to_action_p50_ms'], 'ms')} / "
        f"{_fmt(llm['to_action_p95_ms'], 'ms')} | {_fmt(llm['to_first_audio_p50_ms'], 'ms')}"
        f" / {_fmt(llm['to_first_audio_p95_ms'], 'ms')} |"
    )

    out += [
        "",
        "## By skill",
        "",
        "| Skill | Commands | Correct | WER | End of speech → action p50/p95 ms |",
        "|---|---|---|---|---|",
    ]
    for name, g in summary["skills"].items():
        timing = f"{_fmt(g['to_action_p50_ms'], 'ms')} / {_fmt(g['to_action_p95_ms'], 'ms')}"
        acc, wer = _fmt(g["accuracy"], "%"), _fmt(g["wer"], "%")
        out.append(f"| {name} | {g['n']} | {acc} | {wer} | {timing} |")

    if wrong:
        out += ["", f"## Wrong ({len(wrong)})", ""]
        out += ["| Case | Condition | Said | Heard | Expected | Got |", "|---|---|---|---|---|---|"]
        for r in wrong:
            got = f"{r.got} {r.got_args}" if r.got else ("missed" if r.missed else "-")
            out.append(f"| {r.id} | {r.condition} | {r.text} | {r.heard} | {r.expected} | {got} |")
    out.append("")
    return "\n".join(out)


# ----------------------------------------------------------------------------- regression gate

# How much worse a run may be than the baseline before the gate fails. Latency gets
# more room because timings on a laptop vary with load.
MAX_ACCURACY_DROP = 0.02  # absolute (2 percentage points)
MAX_WER_RISE = 0.015  # absolute
MAX_LATENCY_RISE = 0.25  # relative (25%)


def regressions(summary: dict[str, Any], baseline: dict[str, Any]) -> list[str]:
    """Human-readable reasons this run is worse than the baseline (empty: no regression)."""
    problems: list[str] = []

    def check(where: str, cur: dict[str, Any], base: dict[str, Any]) -> None:
        a, b = cur.get("accuracy"), base.get("accuracy")
        if a is not None and b is not None and a < b - MAX_ACCURACY_DROP:
            problems.append(f"{where}: accuracy {a:.1%} vs baseline {b:.1%}")
        w, bw = cur.get("wer"), base.get("wer")
        if w is not None and bw is not None and w > bw + MAX_WER_RISE:
            problems.append(f"{where}: word error rate {w:.1%} vs baseline {bw:.1%}")
        for key in ("to_action_p95_ms", "eot_p95_ms", "stt_p95_ms"):
            v, bv = cur.get(key), base.get(key)
            if v is not None and bv and v > bv * (1 + MAX_LATENCY_RISE):
                problems.append(f"{where}: {key} {v:.0f} ms vs baseline {bv:.0f} ms")
        if cur.get("cut_off", 0) > base.get("cut_off", 0):
            problems.append(f"{where}: {cur['cut_off']} cut off vs baseline {base['cut_off']}")

    check("overall", summary["overall"], baseline.get("overall", {}))
    for name, cur in summary["conditions"].items():
        if name in baseline.get("conditions", {}):
            check(name, cur, baseline["conditions"][name])
    return problems
