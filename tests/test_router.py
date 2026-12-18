from __future__ import annotations

import pytest

from tommy.eval.cases import EvalCase, load_cases
from tommy.eval.scoring import Prediction, is_correct, missing_args
from tommy.intents import Intent
from tommy.router import route, route_all
from tommy.router.rules import normalize
from tommy.spoken_numbers import parse_duration, parse_number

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
        (
            "Okay, uh open Spotify and play uh blinding lights by the week.",
            "open spotify and play blinding lights by the week",
        ),
        ("play umm hum by the weeknd", "play hum by the weeknd"),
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
        ("one hour and ten minutes", 4200),
        ("half an hour", 1800),
        ("a quarter of an hour", 900),
        ("three quarters of an hour", 2700),
        ("two and a half minutes", 150),
        ("a couple of minutes", 120),
        ("Forty Minutes", 2400),
        ("a few minutes", None),
        ("15", None),
        ("forever", None),
    ],
)
def test_parse_duration(text: str, seconds: int | None) -> None:
    assert parse_duration(text) == seconds


@pytest.mark.parametrize(
    "text",
    [
        "play something relaxing",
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


@pytest.mark.parametrize(
    "text",
    ["play my liked songs", "play my favourite songs", "play my saved tracks", "play my library"],
)
def test_liked_songs_phrasings(text: str) -> None:
    r = route(text)
    assert r is not None and r.args.get("type") == "library"


@pytest.mark.parametrize(
    "text",
    ["play the song", "play it again", "open that", "play that one", "open the site",
     "search for it on youtube", "play the same thing", "close it", "play another one",
     "play the first one", "open the second result"],
)  # fmt: skip
def test_references_to_earlier_conversation_go_to_the_llm(text: str) -> None:
    assert route(text) is None


@pytest.mark.parametrize(
    ("text", "intent"),
    [("turn it up", Intent.VOLUME_CHANGE), ("skip it", Intent.NEXT), ("stop it", Intent.PAUSE),
     ("cancel that", Intent.CANCEL)],
)  # fmt: skip
def test_fixed_phrases_with_it_stay_fast(text: str, intent: Intent) -> None:
    r = route(text)
    assert r is not None and r.intent is intent


def test_the_album_with_a_name_is_not_a_reference() -> None:
    r = route("play the album after hours")
    assert r is not None and r.args == {"query": "after hours", "type": "album"}


def steps(text: str) -> list[tuple[str, dict[str, object]]] | None:
    routes = route_all(text)
    return [(r.intent.value, r.args) for r in routes] if routes else None


def test_two_commands_in_one_sentence() -> None:
    assert steps("Open Chrome and search for YouTube.") == [
        ("system.open_app", {"app": "Google Chrome"}),
        ("web.open_url", {"url": "youtube.com"}),
    ]


def test_and_inside_one_command_is_not_split() -> None:
    assert steps("search for salt and pepper chicken") == [
        ("web.search", {"query": "salt and pepper chicken"})
    ]
    assert steps("open chrome and dance") is None  # unclear half: the LLM gets all of it


def test_no_i_meant_is_a_correction_not_a_cancel() -> None:
    assert route("No, I meant pizza.") is None
    assert steps("no") == [("assistant.cancel", {})]


@pytest.mark.parametrize("text", ["What's the time?", "uh what time is it", "what is the time now"])
def test_clock(text: str) -> None:
    assert steps(text) == [("system.clock", {"show": "time"})]
