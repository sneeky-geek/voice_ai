"""The short prompt and reply format used by Tommy's own fine-tuned model.

A general model needs thousands of tokens of rules and tool descriptions on every turn.
A model trained on Tommy's job already knows them, so it gets a few lines instead, which
is what makes it fast on laptops and phones. Training (training/) and the app both build
prompts here, so they can't drift apart.

The model answers with either plain words to speak, or one action per line:

    > media_play {"query": "jazz", "type": "playlist"}
    > system_volume_change {"direction": "down"}
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

SYSTEM = (
    "You are Tommy, a voice assistant on the user's computer. Reply with actions, one per "
    "line as > name {arguments}, or with one or two short spoken sentences. Today is {date}."
)
END = "<|im_end|>"

Call = tuple[str, dict[str, Any]]
_ACTION = re.compile(r"^>\s*([a-z_]+)\s*(\{.*\})?\s*$")


@dataclass
class Turn:
    user: str
    reply: str = ""  # what the model wrote
    result: str = ""  # what Tommy said after running its actions
    calls: list[Call] = field(default_factory=list)


def write_calls(calls: list[Call]) -> str:
    return "\n".join(f"> {name} {json.dumps(args, ensure_ascii=False)}" for name, args in calls)


def read_reply(text: str) -> tuple[list[Call], str]:
    """The actions in a model reply, and the words to speak when there are none."""
    calls: list[Call] = []
    spoken: list[str] = []
    for line in text.strip().splitlines():
        m = _ACTION.match(line.strip())
        if not m:
            spoken.append(line.strip())
            continue
        try:
            args = json.loads(m.group(2) or "{}")
        except json.JSONDecodeError:
            continue
        if isinstance(args, dict):
            calls.append((m.group(1), args))
    return calls, " ".join(s for s in spoken if s and not s.startswith(">"))


def render_prompt(history: list[Turn], user: str, date: str, now: str = "") -> str:
    """The exact text the model sees (ChatML, thinking switched off).

    ``now``: what is going on, from ``tommy.session.format_now``; only on the newest turn.
    """
    out = [f"<|im_start|>system\n{SYSTEM.replace('{date}', date)}{END}\n"]
    said = ""  # the spoken result of the previous turn's actions
    turns = [*history, Turn(user)]
    for i, turn in enumerate(turns):
        lead = f"(Tommy said: {said})\n" if said else ""
        tail = f"\n[{now}]" if now and i == len(turns) - 1 else ""
        out.append(f"<|im_start|>user\n{lead}{turn.user}{tail}{END}\n<|im_start|>assistant\n")
        said = turn.result
        if turn.reply:
            out.append(f"{turn.reply}{END}\n")
    return "".join(out) + "<think>\n\n</think>\n\n"
