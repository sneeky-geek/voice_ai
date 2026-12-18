"""Run whole conversations through Tommy's brain and check every turn.

    uv run python evals/run_conversations.py            # local model, free
    uv run python evals/run_conversations.py --only real-001 -v

Single commands (run_evals.py) can't catch a Tommy that repeats an old action when you
say "okay", or forgets what you just asked. Here the skills really run, but against a
pretend Mac: nothing opens or plays, and they say what they would say for real.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Any

import yaml

from tommy import skills
from tommy.app import make_brain
from tommy.config import Settings
from tommy.eval.cases import REPO_ROOT, EvalCase
from tommy.eval.fixtures import use_fixed_apps
from tommy.eval.scoring import Prediction, is_correct
from tommy.intents import Intent
from tommy.skills import macos
from tommy.skills.base import Handler, SkillContext, SkillRegistry, SkillResult
from tommy.telemetry.trace import TurnTrace

FILE = REPO_ROOT / "evals" / "conversations.yaml"
# Never right in a spoken reply: talk about its own workings, or markdown.
NEVER = re.compile(r"(?i)background information|\btools?\b|brackets|\*\*|https?://|^\s*[-#]", re.M)

TALK = {i for i in Intent if i.value.startswith("assistant.") or i is Intent.CLOCK}

Action = tuple[Intent, dict[str, Any]]


def pretend_mac() -> None:
    """Skills run for real, but nothing reaches the Mac, Spotify or YouTube."""

    async def run(*cmd: str, timeout: float = 10.0) -> str:
        return "50"  # also a believable volume

    def says(template: str) -> Handler:
        async def handler(args: Any, ctx: SkillContext) -> SkillResult:
            return SkillResult(template.format(**args.model_dump()))

        return handler

    media = {
        Intent.PLAY: says("Playing {query}."),
        Intent.PAUSE: says("Paused."),
        Intent.RESUME: says("Playing."),
        Intent.NEXT: says("Next song."),
        Intent.PREVIOUS: says("Previous song."),
        Intent.YOUTUBE_PLAY: says("Playing {query} on YouTube."),
        Intent.YOUTUBE_SEARCH: says("Here are YouTube results for {query}."),
    }
    real = skills.default_registry()
    pretend = [
        replace(real.get(i), handler=media.get(i, real.get(i).handler)) for i in Intent if i in real
    ]
    skills.default_registry = lambda: SkillRegistry(pretend)
    macos.run = run
    use_fixed_apps()


def use_mlx(model: str, adapter: str | None) -> None:
    """Serve the fine-tuned brain from MLX instead of Ollama: no export needed."""
    from mlx_lm import load, stream_generate

    from tommy.brain import tuned

    net, tokenizer = load(model, adapter_path=adapter)[:2]

    async def generate(prompt: str) -> AsyncIterator[str]:
        for part in stream_generate(net, tokenizer, prompt, max_tokens=160):
            yield part.text

    tuned.ollama_generate = lambda *_, **__: generate


def real_name(args: dict[str, Any]) -> dict[str, Any]:
    """'VS Code' and 'Chrome' count as the apps they open."""
    app = args.get("app")
    return {**args, "app": macos.resolve_app(app) or app} if app else args


def parse_action(node: Any) -> Action:
    """An intent name, or {intent: {args}}."""
    if isinstance(node, dict):
        ((name, args),) = node.items()
        return Intent(name), args
    return Intent(node), {}


def matches(expected: list[Action], got: list[Action]) -> bool:
    return len(expected) == len(got) and all(
        is_correct(
            EvalCase(id="conv-000", text="x", intent=intent, args=args), Prediction(did[0], did[1])
        )
        for (intent, args), did in zip(expected, got, strict=True)
    )


def problems(turn: dict[str, Any], got: list[Action], reply: str) -> list[str]:
    out = []
    options = turn.get("one_of") or [turn.get("calls", [])]
    if not any(matches([parse_action(a) for a in option], got) for option in options):
        out.append(f"did {[(i.value, a) for i, a in got]}, wanted {options}")
    if turn.get("silent"):
        if reply.strip():
            out.append("should have said nothing")
    elif not reply.strip():
        out.append("said nothing")
    if (want := turn.get("reply")) and not re.search(_flags_first(want), reply):
        out.append(f"reply lacks /{want}/")
    if (bad := turn.get("not")) and re.search(bad, reply):
        out.append(f"reply has /{bad}/")
    if NEVER.search(reply):
        out.append("talks about its own workings or uses markup")
    return out


def _flags_first(pattern: str) -> str:
    return "(?i)" + pattern.replace("(?i)", "")


async def converse(conv: dict[str, Any], settings: Settings, verbose: bool) -> list[dict[str, Any]]:
    ctx = SkillContext()  # notes stay in memory
    brain = make_brain(settings, ctx)
    rows = []
    for turn in conv["turns"]:
        ctx.calls.clear()
        t0 = time.perf_counter()
        reply = "".join([c async for c in brain.respond(turn["say"], TurnTrace())])
        ms = (time.perf_counter() - t0) * 1000
        wrong = problems(
            turn, [(c.intent, real_name(c.args)) for c in ctx.calls if c.intent not in TALK], reply
        )
        rows.append({"id": conv["id"], "say": turn["say"], "reply": reply, "wrong": wrong,
                     "ms": ms})  # fmt: skip
        if verbose or wrong:
            print(f"{'✗' if wrong else '✓'} {conv['id']:18} {turn['say']!r} -> {reply!r}")
            for w in wrong:
                print(f"      {w}")
    return rows


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--only", help="conversation id, or how it starts, e.g. blind2")
    p.add_argument("--llm", choices=["local", "tuned", "claude"], default="local",
                   help="claude is billed")  # fmt: skip
    p.add_argument("--mlx", metavar="MODEL", help="run a model straight from training (MLX)")
    p.add_argument("--adapter", help="with --mlx: folder of LoRA add-ons, e.g. training/runs/x")
    p.add_argument("--model", help="Ollama or Claude model name")
    p.add_argument("--min", type=float, default=0.0, help="fail below this share of good turns")
    p.add_argument("-v", "--verbose", action="store_true", help="show every turn")
    a = p.parse_args()

    pretend_mac()
    key = {"local": "local_model", "tuned": "tuned_model", "claude": "llm_model"}[a.llm]
    if a.mlx:
        a.llm = "tuned"
        use_mlx(a.mlx, a.adapter)
    settings = Settings(llm_backend=a.llm, **({key: a.model} if a.model else {}))
    await make_brain(settings, SkillContext()).warm_up()
    rows: list[dict[str, Any]] = []
    for conv in yaml.safe_load(FILE.read_text())["conversations"]:
        if conv["id"].startswith(a.only or ""):
            rows += await converse(conv, settings, a.verbose)

    good = sum(not r["wrong"] for r in rows)
    slow = sorted(r["ms"] for r in rows)
    print(f"\n{good}/{len(rows)} turns right ({good / len(rows):.0%}), "
          f"median {slow[len(slow) // 2]:.0f} ms, slowest {slow[-1]:.0f} ms")  # fmt: skip
    out = REPO_ROOT / "logs" / "evals" / f"{time.strftime('%Y%m%d-%H%M%S')}-conversations.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=2))
    sys.exit(1 if good / len(rows) < a.min else 0)


if __name__ == "__main__":
    asyncio.run(main())
