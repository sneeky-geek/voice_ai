"""Scoring a prediction against an eval case.

A prediction is the intent Tommy chose plus the arguments it passed. It is correct when
the intent matches and every expected argument is present with the same value (strings
compared case-insensitively). Extra arguments are allowed: "play blinding lights" with
type="track" added still counts.

Free-text search queries (the `query` argument) can't be judged by exact text: "lo-fi"
and "lo-fi music" find the same thing. A query counts when it contains every meaningful
word of the expected one, ignoring filler like "the", "some", "music", "new".
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from tommy.eval.cases import EvalCase
from tommy.intents import Intent


@dataclass(frozen=True)
class Prediction:
    intent: Intent | None
    args: Mapping[str, Any]


_FILLER = frozenset({
    "a", "an", "the", "some", "me", "my", "of", "from", "for", "to", "that", "this",
    "music", "song", "songs", "video", "videos", "new", "latest",
})  # fmt: skip


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text.lower()) if w not in _FILLER}


def _bare_url(url: Any) -> Any:
    """'https://www.github.com/' -> 'github.com'."""
    if not isinstance(url, str):
        return url
    return url.strip().lower().split("://")[-1].removeprefix("www.").rstrip("/")


def _same_query(expected: Any, got: Any) -> bool:
    if not (isinstance(expected, str) and isinstance(got, str)):
        return _same(expected, got)
    return _words(expected) <= _words(got)


def _same(expected: Any, got: Any) -> bool:
    if isinstance(expected, str) and isinstance(got, str):
        return expected.strip().lower() == got.strip().lower()
    if isinstance(expected, bool) or isinstance(got, bool):
        return expected is got
    if isinstance(expected, int | float) and isinstance(got, int | float):
        return float(expected) == float(got)
    return bool(expected == got)


def missing_args(case: EvalCase, pred: Prediction) -> list[str]:
    """Expected arguments that are absent or have a different value."""

    def ok(key: str, value: Any) -> bool:
        if key not in pred.args:
            return False
        if key == "query":
            return _same_query(value, pred.args[key])
        if key == "url":
            return _same(_bare_url(value), _bare_url(pred.args[key]))
        return _same(value, pred.args[key])

    return [k for k, v in case.args.items() if not ok(k, v)]


def is_correct(case: EvalCase, pred: Prediction) -> bool:
    return pred.intent == case.intent and not missing_args(case, pred)


# Answers and clarifying questions have no skill call to check arguments on.
INTENT_ONLY = frozenset({Intent.ANSWER, Intent.CLARIFY})


def score(case: EvalCase, pred: Prediction) -> bool:
    if case.intent in INTENT_ONLY:
        return pred.intent == case.intent
    return is_correct(case, pred)


def predict_from_turn(calls: list[tuple[Intent, dict[str, Any]]], reply: str) -> Prediction:
    """What Tommy did: its first skill call, else a question (clarify) or an answer."""
    if calls:
        return Prediction(calls[0][0], calls[0][1])
    return Prediction(Intent.CLARIFY if reply.rstrip().endswith("?") else Intent.ANSWER, {})
