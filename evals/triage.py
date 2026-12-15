"""Turn real mistakes into eval cases.

Run Tommy with --save-audio so each turn's audio is kept, then:

    uv run python evals/triage.py list                 # recent turns that have audio
    uv run python evals/triage.py add 3f2a9c1b7d4e \\
        --text "play blinding lights by the weeknd" --intent media.play \\
        --args '{"query": "blinding lights", "artist": "the weeknd", "kind": "track"}'

`add` gives the turn the next real-NNN id, copies its audio to evals/audio/real-NNN.wav
and appends the case to evals/cases.yaml. From then on the audio eval replays your real
voice for that command, so the same mistake can't come back unnoticed.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from tommy.eval.cases import AUDIO_DIR, CASES_PATH, REPO_ROOT, EvalCase, load_cases

TURN_LOG = REPO_ROOT / "logs" / "turns.jsonl"


def read_turns(path: Path = TURN_LOG) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def next_id(cases: list[EvalCase]) -> str:
    nums = [int(m.group(1)) for c in cases if (m := re.fullmatch(r"real-(\d{3})", c.id))]
    return f"real-{max(nums, default=0) + 1:03d}"


def case_line(case: EvalCase) -> str:
    """One flow-style YAML line, like the rest of cases.yaml (JSON is valid YAML)."""
    parts = [f"id: {case.id}", f"text: {json.dumps(case.text)}", f"intent: {case.intent.value}"]
    if case.args:
        parts.append(f"args: {json.dumps(case.args)}")
    if case.tags:
        parts.append(f"tags: [{', '.join(case.tags)}]")
    return "  - {" + ", ".join(parts) + "}\n"


def add_case(
    turn: dict[str, Any],
    *,
    text: str,
    intent: str,
    args: dict[str, Any],
    tags: list[str],
    cases_path: Path = CASES_PATH,
    audio_dir: Path = AUDIO_DIR,
) -> EvalCase:
    audio = Path(turn.get("audio", ""))
    if not turn.get("audio") or not audio.exists():
        raise SystemExit(f"turn {turn['turn_id']} has no saved audio (run tommy --save-audio)")
    case = EvalCase.model_validate({
        "id": next_id(load_cases(cases_path)), "text": text, "intent": intent,
        "args": args, "tags": ["real", *tags],
    })  # fmt: skip
    text_now = cases_path.read_text(encoding="utf-8")
    if "# ---------- Real turns" not in text_now:
        text_now += "\n  # ---------- Real turns (added by evals/triage.py) ----------\n"
    cases_path.write_text(text_now + case_line(case), encoding="utf-8")
    load_cases(cases_path)  # fail loudly if the file no longer parses
    audio_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(audio, audio_dir / f"{case.id}.wav")
    return case


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list", help="recent turns with saved audio")
    ls.add_argument("-n", type=int, default=20)
    add = sub.add_parser("add", help="make a turn an eval case")
    add.add_argument("turn_id")
    add.add_argument("--text", required=True, help="what you actually said")
    add.add_argument("--intent", required=True, help="what Tommy should have done")
    add.add_argument("--args", default="{}", help="expected arguments as JSON")
    add.add_argument("--tags", default="", help="comma-separated, e.g. fast-path or llm")
    a = p.parse_args(argv)

    turns = [t for t in read_turns() if t.get("audio")]
    if a.cmd == "list":
        if not turns:
            print("no turns with audio yet: run `uv run tommy --save-audio`")
        for t in turns[-a.n :]:
            print(f"{t['turn_id']}  {t['ts']}  [{t['outcome']}]  heard {t['transcript']!r}"
                  f"  -> {t['response'][:50]!r}")  # fmt: skip
        return

    match = [t for t in turns if t["turn_id"].startswith(a.turn_id)]
    if len(match) != 1:
        sys.exit(f"{len(match)} turns with audio match {a.turn_id!r}")
    case = add_case(match[0], text=a.text, intent=a.intent, args=json.loads(a.args),
                    tags=[t for t in a.tags.split(",") if t])  # fmt: skip
    print(f"added {case.id}: {case.text!r} -> {case.intent.value} (audio in evals/audio/)")


if __name__ == "__main__":
    main()
