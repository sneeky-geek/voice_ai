"""Fast-path router: deterministic rules for common commands, no LLM (~1 ms).

Rules only fire when the command is unambiguous; anything vague ("play something
relaxing", "open github", "make it louder") falls through to Claude. A wrong fast-path
answer is worse than a slightly slower right one, so rules stay conservative.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from tommy.intents import Intent
from tommy.skills.macos import resolve_app
from tommy.skills.sites import resolve_site


@dataclass(frozen=True)
class Route:
    intent: Intent
    args: dict[str, Any] = field(default_factory=dict)


# ----------------------------------------------------------------------------- normalizing

_FILLERS_START = re.compile(
    r"^(?:(?:hey |ok |okay )?tommy[, ]+|uh+ |um+ |so |well |ok |okay |alright "
    r"|please |can you |could you |would you |will you |i want to |i'd like to "
    r"|go ahead and |just )+"
)
_FILLERS_END = re.compile(r"(?: please| for me| now| thanks| thank you)+$")


def normalize(text: str) -> str:
    """Lower-case, drop punctuation (except dots inside words like 'youtube.com'), fillers."""
    t = text.lower().strip().replace("%", " percent")
    t = re.sub(r"[!?,;:\"]", " ", t)
    t = re.sub(r"\.(?!\w)", " ", t)  # sentence dots, not 'youtube.com'
    t = re.sub(r"\s+", " ", t).strip()
    t = _FILLERS_START.sub("", t)
    t = _FILLERS_END.sub("", t).strip()
    return t


# ----------------------------------------------------------------------------- numbers

_UNITS = {
    "zero": 0, "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19,
}  # fmt: skip
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
         "eighty": 80, "ninety": 90}  # fmt: skip


def parse_number(words: str) -> float | None:
    """'25', 'twenty five', 'twenty-five', 'a', 'half an', '1.5' -> number."""
    w = words.strip().replace("-", " ")
    if re.fullmatch(r"\d+(?:\.\d+)?", w):
        return float(w)
    if w in ("half a", "half an", "half"):
        return 0.5
    total = 0
    parts = w.split()
    if not parts:
        return None
    for part in parts:
        if part in _TENS:
            total += _TENS[part]
        elif part in _UNITS:
            total += _UNITS[part]
        elif part == "hundred":
            total = max(total, 1) * 100
        else:
            return None
    return float(total)


_DURATION = re.compile(
    r"(?P<n>[\w.\- ]+?) ?(?P<unit>seconds?|secs?|minutes?|mins?|hours?|hrs?)"
    r"(?: and (?:a )?(?P<half>half))?"
)
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600}


def parse_duration(text: str) -> int | None:
    """'10 minutes', 'one hour', 'an hour and a half', '1 hour 30 minutes' -> seconds."""
    total = 0.0
    found = False
    for m in _DURATION.finditer(text):
        n = parse_number(m.group("n").removeprefix("and ").strip())
        if n is None:
            return None
        if m.group("half"):
            n += 0.5
        total += n * _UNIT_SECONDS[m.group("unit")[0]]
        found = True
    return int(total) if found and total > 0 else None


# ----------------------------------------------------------------------------- rules

Rule = Callable[[str], Route | None]
_RULES: list[Rule] = []
# Fixed phrases ("pause", "turn it up", "skip it") mean the same thing whatever was said
# before, so they stay on the fast path even when they contain "it" or "that".
_CONTEXT_FREE: set[Rule] = set()

# Words that point back at earlier conversation ("play the song", "open it", "do that
# again"). Only the LLM knows what they refer to, because it has the conversation history.
_REFERENCE = re.compile(
    r"\b(?:it|that|this|these|those|them|again|same|another|one more|the other"
    r"|the (?:first|second|third|fourth|fifth|last|next|previous|top)\b"
    r"|the (?:song|track|video|playlist|album|one|movie|show|app|site|website|link|page)"
    r"(?=$| (?:again|you|i|we|from before|from earlier|before|earlier|last time)\b))\b"
)


def rule(fn: Rule) -> Rule:
    _RULES.append(fn)
    return fn


def _exact(intent: Intent, *phrases: str, **args: Any) -> Rule:
    pattern = re.compile(r"^(?:" + "|".join(phrases) + r")$")

    def match(t: str) -> Route | None:
        return Route(intent, dict(args)) if pattern.match(t) else None

    _CONTEXT_FREE.add(match)
    return rule(match)


_exact(Intent.CONFIRM, r"(?:yes|yeah|yep|sure)(?: confirm| go ahead| do it| please)", "confirm",
       "go ahead", "do it")  # fmt: skip
_exact(Intent.CANCEL, "cancel", "cancel that", "never ?mind", "forget it", "stop",
       r"no(?: (?:don't|do not|stop|cancel)(?: \w+)*)?")  # fmt: skip
_exact(Intent.HELP, "what can you do", "help", "what do you do")
_exact(Intent.SMALLTALK, "thanks(?: tommy)?", "thank you(?: tommy)?", "cheers")

_exact(Intent.CLOCK, r"what(?:'s| is)(?: the)?(?: current)? time(?: is it)?(?: right)?",
       r"what time is it(?: right)?", "tell me the time", r"(?:do you )?have the time",
       show="time")  # fmt: skip
_exact(Intent.CLOCK, r"what(?:'s| is)(?: the| today's)(?: current)? date(?: today)?",
       r"what(?:'s| is) today(?:'s date)?", r"what day is (?:it|today)(?: today)?",
       r"what(?:'s| is) the day(?: today)?", "what date is it(?: today)?",
       show="date")  # fmt: skip

_exact(Intent.PAUSE, r"(?:pause|stop)(?: the)?(?: music| song| playback| it)?")
_exact(Intent.RESUME, "resume", r"continue(?: playing)?", r"play(?: music)?", "unpause",
       r"resume(?: the)? music")  # fmt: skip
_exact(Intent.NEXT, r"(?:next|skip)(?: song| track| this| this song| it)?")
_exact(Intent.PREVIOUS, r"(?:previous|last)(?: song| track)?",
       r"go back(?: to the (?:last|previous) (?:song|track))?")  # fmt: skip

_exact(Intent.VOLUME_CHANGE, r"(?:turn )?(?:the )?volume up", r"turn it up", "louder",
       direction="up")  # fmt: skip
_exact(Intent.VOLUME_CHANGE, r"(?:turn )?(?:the )?volume down", r"turn it down", "quieter",
       "softer", direction="down")  # fmt: skip
_exact(Intent.VOLUME_SET, r"(?:max|maximum|full) volume", r"volume (?:max|maximum|full)",
       level=100)  # fmt: skip
_exact(Intent.MUTE, "mute", r"mute (?:the )?(?:sound|volume|audio)", muted=True)
# "on mute" is how speech-to-text often hears "unmute".
_exact(Intent.MUTE, "unmute", "un mute", "on mute", muted=False)

_VOLUME_SET = re.compile(r"^(?:set )?(?:the )?volume (?:to |at )?(?P<n>[\w\- ]+?)(?: percent| %)?$")


@rule
def volume_set(t: str) -> Route | None:
    m = _VOLUME_SET.match(t)
    n = parse_number(m.group("n")) if m else None
    if n is None or not 0 <= n <= 100:
        return None
    return Route(Intent.VOLUME_SET, {"level": int(n)})


_TIMER = re.compile(r"^(?:set |start )?(?:an? )?timer (?:for )?(?P<d>.+)$|^(?P<d2>.+) timer$")


@rule
def timer(t: str) -> Route | None:
    m = _TIMER.match(t)
    if not m:
        return None
    seconds = parse_duration(m.group("d") or m.group("d2"))
    return Route(Intent.TIMER_SET, {"seconds": seconds}) if seconds else None


_DOMAIN = re.compile(r"^[a-z0-9\-]+(?:\.[a-z0-9\-]+)*\.(?:com|org|net|in|io|ai|dev|co|app)$")
_OPEN = re.compile(r"^(?P<verb>open|launch|start|go to)(?: up)? (?P<x>.+)$")
_QUIT = re.compile(r"^(?:quit|close|exit|kill)(?: the)? (?P<x>.+)$")


@rule
def open_thing(t: str) -> Route | None:
    m = _OPEN.match(t)
    if not m:
        return None
    target = m.group("x")
    if _DOMAIN.match(target):
        return Route(Intent.OPEN_URL, {"url": target})
    site = resolve_site(target)
    app = None if m.group("verb") == "go to" else resolve_app(target)
    if app:
        return Route(Intent.OPEN_APP, {"app": app})
    return Route(Intent.OPEN_URL, {"url": site}) if site else None  # else the LLM decides


@rule
def quit_thing(t: str) -> Route | None:
    m = _QUIT.match(t)
    app = resolve_app(m.group("x")) if m else None
    return Route(Intent.QUIT_APP, {"app": app}) if app else None


_YT_PLAY = re.compile(r"^(?:play|watch|put on) (?P<q>.+?) on youtube$")
_YT_SEARCH = re.compile(
    r"^(?:search|find|look up|show me)(?: for)? (?P<q>.+?) on youtube$"
    r"|^(?:search )?youtube(?: search)?(?: for)? (?P<q2>.+)$"
    r"|^search youtube for (?P<q3>.+)$"
)


@rule
def youtube(t: str) -> Route | None:
    if m := _YT_PLAY.match(t):
        return Route(Intent.YOUTUBE_PLAY, {"query": m.group("q").removeprefix("the ")})
    if m := _YT_SEARCH.match(t):
        q = m.group("q") or m.group("q2") or m.group("q3")
        return Route(Intent.YOUTUBE_SEARCH, {"query": q.removeprefix("for ").removeprefix("the ")})
    return None


_WEB = re.compile(
    r"^(?:google|search google for|search the web for|search for|look up|search) (?P<q>.+)$"
)


@rule
def web_search(t: str) -> Route | None:
    m = _WEB.match(t)
    if m and (site := resolve_site(m.group("q"))):
        return Route(Intent.OPEN_URL, {"url": site})  # "search for youtube": they want the site
    return Route(Intent.WEB_SEARCH, {"query": m.group("q")}) if m else None


# Vague requests go to Claude, which can pick a sensible playlist.
_VAGUE_PLAY = re.compile(
    r"^(?:some|something|anything|music|a song|songs|that|it|this)\b|music$"
    r"|\b(?:videos?|new|latest|album)$|\b(?:new|latest|from the)\b"
)
_PLAY = re.compile(r"^(?P<shuffle>shuffle|play)(?: me)? (?P<q>.+)$")


@rule
def play(t: str) -> Route | None:
    m = _PLAY.match(t)
    if not m:
        return None
    q = m.group("q")
    shuffle = m.group("shuffle") == "shuffle"
    if re.fullmatch(
        r"(?:my )?(?:(?:liked|saved|favou?rite) (?:songs|tracks|music)|library|music library"
        r"|favou?rites|likes)",
        q,
    ):
        args: dict[str, Any] = {"query": "liked songs", "type": "library"}
        if shuffle:
            args["shuffle"] = True
        return Route(Intent.PLAY, args)
    if shuffle or _VAGUE_PLAY.search(q) or " on " in q:
        return None
    if am := re.fullmatch(r"the (?:album|record) (?P<q>.+)", q):
        return Route(Intent.PLAY, {"query": am.group("q"), "type": "album"})
    if pm := re.fullmatch(r"(?:the |my )?(?P<q>.+?) playlist", q):
        return Route(Intent.PLAY, {"query": pm.group("q"), "type": "playlist"})
    if bm := re.fullmatch(r"(?P<q>.+?) by (?P<artist>.+)", q):
        return Route(Intent.PLAY, {"query": bm.group("q"), "artist": bm.group("artist")})
    if sm := re.fullmatch(r"(?P<q>.+?) songs", q):
        return Route(Intent.PLAY, {"query": sm.group("q")})
    return Route(Intent.PLAY, {"query": q})


def route(text: str) -> Route | None:
    """Return the fast-path route for a transcript, or None to hand it to Claude."""
    t = normalize(text)
    if not t:
        return None
    refers_back = bool(_REFERENCE.search(t))
    for r in _RULES:
        if refers_back and r not in _CONTEXT_FREE:
            continue
        if (result := r(t)) is not None:
            return result
    return None


_AND = re.compile(r",? (?:and then|and also|and|then) ", re.I)


def route_all(text: str) -> list[Route] | None:
    """Like ``route``, but also splits "open chrome and search for cats" into both actions.

    Only when every part is a clear command on its own, so "search for salt and pepper"
    stays one search. None: hand the whole thing to the LLM.
    """
    parts = _AND.split(text.strip())
    if len(parts) > 1:
        routes = [route(p) for p in parts]
        if all(r is not None and r.intent not in _NOT_STEPS for r in routes):
            return [r for r in routes if r is not None]
    single = route(text)
    return [single] if single else None


_NOT_STEPS = {Intent.CONFIRM, Intent.CANCEL, Intent.HELP, Intent.SMALLTALK}
