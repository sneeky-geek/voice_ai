from __future__ import annotations

import pytest

from tommy.eval.cases import EvalCase, load_cases
from tommy.eval.scoring import Prediction, is_correct, missing_args
from tommy.intents import Intent
from tommy.router import route
from tommy.router.rules import normalize, parse_duration, parse_number

CASES = load_cases()
FAST = [c for c in CASES if "fast-path" in c.tags]
NOT_FAST = [c for c in CASES if "fast-path" not in c.tags]


@pytest.mark.parametrize("case", FAST, ids=lambda c: c.id)
def test_fast_path_cases_route_correctly(case: EvalCase) -> None:
    r = route(case.text)
    assert r is not None, f"{case.text!r} fell through to the LLM"
    pred = Prediction(r.intent, r.args)
    assert is_correct(case, pred), (
        f"{case.text!r} -> {r.intent} {r.args}, missing {missing_args(case, pred)}"
    )


@pytest.mark.parametrize("case", NOT_FAST, ids=lambda c: c.id)
def test_other_cases_are_never_routed_wrongly(case: EvalCase) -> None:
    """The fast path may skip a command, but must never get one wrong."""
    r = route(case.text)
    if r is not None:
        assert is_correct(case, Prediction(r.intent, r.args)), f"{case.text!r} -> {r}"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Hey Tommy, open Chrome please.", "open chrome"),
        ("can you play coldplay for me", "play coldplay"),
        ("go to youtube.com", "go to youtube.com"),
        ("set volume to 30%", "set volume to 30 percent"),
    ],
)
def test_normalize(text: str, expected: str) -> None:
    assert normalize(text) == expected


@pytest.mark.parametrize(
    ("words", "n"),
    [
        ("25", 25),
        ("twenty five", 25),
        ("twenty-five", 25),
        ("a", 1),
        ("1.5", 1.5),
        ("banana", None),
    ],
)
def test_parse_number(words: str, n: float | None) -> None:
    assert parse_number(words) == n


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("10 minutes", 600),
        ("thirty seconds", 30),
        ("one hour", 3600),
        ("an hour and a half", 5400),
        ("1 hour 30 minutes", 5400),
        ("forever", None),
    ],
)
def test_parse_duration(text: str, seconds: int | None) -> None:
    assert parse_duration(text) == seconds


@pytest.mark.parametrize(
    "text",
    [
        "play something relaxing",
        "go to gmail",
        "open my gym playlist",
        "play the new taylor swift album",
        "what's the weather",
        "book a flight to goa",
    ],
)
def test_vague_commands_go_to_claude(text: str) -> None:
    assert route(text) is None


def test_unknown_app_is_not_guessed() -> None:
    assert route("open photoshop") is None


def test_youtube_play() -> None:
    r = route("play lofi beats on youtube")
    assert r is not None
    assert r.intent is Intent.YOUTUBE_PLAY
    assert r.args == {"query": "lofi beats"}


def test_query_scoring_ignores_filler_but_not_meaning() -> None:
    case = EvalCase(id="mus-999", text="x", intent=Intent.PLAY, args={"query": "lo-fi"})
    assert is_correct(case, Prediction(Intent.PLAY, {"query": "lo-fi music"}))
    assert not is_correct(case, Prediction(Intent.PLAY, {"query": "jazz"}))
    other = EvalCase(id="mus-998", text="x", intent=Intent.PLAY, args={"query": "dune trailer"})
    assert not is_correct(other, Prediction(Intent.PLAY, {"query": "dune"}))
