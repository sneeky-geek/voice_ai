"""Writes the training examples: simulated conversations with the right reply to each line.

    uv run python -m training.make_data            # training/data/{train,valid}.jsonl

A pretend user says things ("moves"); each move knows what Tommy should do, given what
just happened. Every user line becomes one example: the conversation so far -> the reply.
Anything close to a sentence in the evals is thrown away, so the evals stay a fair exam.
"""

from __future__ import annotations

import argparse
import difflib
import json
import random
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

import yaml

from tommy.brain.compact import Call, Turn, write_calls
from tommy.eval.cases import REPO_ROOT, load_cases
from tommy.skills.system import describe_duration
from training import words as w

OUT = REPO_ROOT / "training" / "data"
CANT = "Sorry, I can't do that yet."
HUH = "Sorry, what was that?"


@dataclass
class World:
    """What has happened so far in one simulated conversation."""

    r: random.Random
    turns: list[Turn] = field(default_factory=list)
    app: str = ""  # last app opened
    artist: str = ""  # last artist played
    song: str = ""
    last: list[Call] = field(default_factory=list)  # last actions
    topic: str = ""  # what kind of thing was last searched or played
    kinds: list[str] = field(default_factory=list)

    def pick(self, options: list[str] | tuple[str, ...]) -> str:
        return self.r.choice(options)


# A move returns (what the user says, Tommy's reply as text or actions, spoken result).
Move = tuple[str, str | list[Call], str]
MOVES: dict[str, tuple[float, Callable[[World], Move | None]]] = {}


def move(weight: float) -> Callable[[Callable[[World], Move | None]], Callable[..., Move | None]]:
    def add(fn: Callable[[World], Move | None]) -> Callable[..., Move | None]:
        MOVES[fn.__name__] = (weight, fn)
        return fn

    return add


# ------------------------------------------------------------------ single actions


def _open_app(m: World) -> tuple[str, Call, str]:
    app = m.pick(w.APPS)
    m.app = app
    return app, ("system_open_app", {"app": app}), f"Opening {app}."


@move(5)
def open_app(m: World) -> Move:
    app, call, said = _open_app(m)
    return m.pick(w.OPEN).format(app), [call], said


@move(2)
def quit_app(m: World) -> Move:
    app = m.pick(w.APPS)
    return m.pick(w.QUIT).format(app), [("system_quit_app", {"app": app})], f"Closed {app}."


@move(5)
def open_site(m: World) -> Move:
    name, url = m.r.choice(w.SITES)
    said = m.pick(w.OPEN_SITE).format(name)
    return said, [("web_open_url", {"url": url})], f"Opening {url}."


@move(5)
def play_song(m: World) -> Move:
    song, artist = m.r.choice(w.SONGS)
    m.song, m.artist = song, artist
    if m.r.random() < 0.5:
        return (m.pick(w.PLAY).format(f"{song} by {artist}"),
                [("media_play", {"query": song, "artist": artist})],
                f"Playing {song} by {artist}.")  # fmt: skip
    return (m.pick(w.PLAY).format(song), [("media_play", {"query": song})],
            f"Playing {song} by {artist}.")  # fmt: skip


@move(3)
def play_artist(m: World) -> Move:
    _, artist = m.r.choice(w.SONGS)
    m.artist, m.song = artist, ""
    return (m.pick(w.PLAY_ARTIST).format(artist),
            [("media_play", {"query": artist, "type": "artist"})], f"Playing {artist}.")  # fmt: skip


@move(6)
def play_mood(m: World) -> Move:
    said, query = m.r.choice(w.MOODS)
    m.artist = m.song = ""
    return (m.pick(w.PLAY_MOOD).format(said),
            [("media_play", {"query": query, "type": "playlist"})], f"Playing {query}.")  # fmt: skip


@move(2)
def play_album(m: World) -> Move:
    album, artist = m.r.choice(w.ALBUMS)
    m.artist, m.song = artist, ""
    if m.r.random() < 0.35:
        latest = m.pick(("latest", "new", "newest"))
        return (f"play {artist}'s {latest} album",
                [("media_play", {"query": f"{artist} latest album", "type": "album"})],
                f"Playing {album} by {artist}.")  # fmt: skip
    return (m.pick(("play the album {}", "put on the {} album", "I want to hear {} the album"))
            .format(album), [("media_play", {"query": album, "type": "album"})],
            f"Playing {album} by {artist}.")  # fmt: skip


@move(1.5)
def play_library(m: World) -> Move:
    args: dict[str, object] = {"query": "liked songs", "type": "library"}
    said = m.pick(w.LIBRARY)
    if "shuffle" in said:
        args["shuffle"] = True
    return said, [("media_play", args)], "Playing your liked songs."


@move(6)
def controls(m: World) -> Move:
    name, args, phrases, said = m.r.choice(w.CONTROLS)
    return m.pick(phrases), [(name, dict(args))], said


@move(2)
def volume_set(m: World) -> Move:
    n = m.r.choice(range(5, 101, 5))
    spoken = m.pick((str(n), f"{n} percent", f"{n}%", w.number(n)))
    return (m.pick(("volume at {}", "put the volume at {}", "turn it to {}", "make the volume {}",
                    "drop it to {}", "sound to {} please")).format(spoken),
            [("system_volume_set", {"level": n})], f"Volume {n} percent.")  # fmt: skip


@move(5)
def timer(m: World) -> Move:
    said, seconds = w.duration(m.r)
    if m.r.random() < 0.4:
        label, phrase = m.r.choice(w.REMINDERS)
        return (phrase.format(said), [("timer_set", {"seconds": seconds, "label": label})],
                f"{describe_duration(seconds).capitalize()} {label} timer, starting now.")  # fmt: skip
    return (m.pick(w.TIMER).format(said), [("timer_set", {"seconds": seconds})],
            f"{describe_duration(seconds).capitalize()} timer, starting now.")  # fmt: skip


@move(4)
def youtube(m: World) -> Move:
    topic = m.pick(w.TOPICS)
    m.topic = topic
    if m.r.random() < 0.5:
        return (m.pick(w.YT_PLAY).format(topic), [("media_youtube_play", {"query": topic})],
                f"Playing {topic} on YouTube.")  # fmt: skip
    return (m.pick(w.YT_SEARCH).format(topic), [("media_youtube_search", {"query": topic})],
            f"Here are YouTube results for {topic}.")  # fmt: skip


@move(3)
def web_search(m: World) -> Move:
    topic = m.pick(w.TOPICS)
    m.topic = topic
    said = m.pick(w.SEARCH).format(topic)
    return said, [("web_search", {"query": topic})], f"Searching for {topic}."


@move(4)
def live_info(m: World) -> Move:
    said, query = m.r.choice(w.live(m.r))
    return said, [("web_search", {"query": query})], f"Searching for {query}."


@move(5)
def two_things(m: World) -> Move | None:
    simple = [open_app, quit_app, open_site, play_song, play_mood, controls, volume_set, timer,
              youtube, web_search]  # fmt: skip
    a, b = (fn(m) for fn in m.r.sample(simple, 2))
    assert a and b and not isinstance(a[1], str) and not isinstance(b[1], str)
    join = m.pick((" and ", " and then ", ", then ", " and also ", ". Also "))
    return a[0].rstrip(".") + join + b[0], a[1] + b[1], f"{a[2]} {b[2]}"


@move(1.5)
def two_apps(m: World) -> Move:
    a, b = m.r.sample(w.APPS, 2)
    verb = m.pick(("open", "launch", "start up", "bring up"))
    return (f"{verb} {a} and {b}", [("system_open_app", {"app": a}), ("system_open_app",
            {"app": b})], f"Opening {a}. Opening {b}.")  # fmt: skip


# ------------------------------------------------------------------ no action


@move(11)
def cannot(m: World) -> Move:
    said, request = w.unsupported(m.r)
    return said, [("assistant_unsupported", {"request": request})], CANT


@move(9)
def fact(m: World) -> Move:
    q, a = w.fact(m.r)
    return q, a, ""


@move(60)
def follow_up_fact(m: World) -> Move | None:
    if not m.kinds or m.kinds[-1] != "capital":
        return None
    country, city = m.r.choice(w.CAPITALS)
    return (
        m.pick(("and {}?", "what about {}?", "and for {}?", "{}?")).format(country),
        f"{city}.",
        "",
    )


@move(2)
def capital(m: World) -> Move:
    country, city = m.r.choice(w.CAPITALS)
    return (m.pick(("what's the capital of {}", "capital of {}?", "which city is the capital of {}"))
            .format(country), f"The capital of {country} is {city}.", "")  # fmt: skip


@move(5)
def small_talk(m: World) -> Move:
    said, replies = m.r.choice(w.SMALL_TALK)
    return m.pick(said), m.pick(replies), ""


@move(4)
def garbled(m: World) -> Move:
    return w.garble(m.r), HUH, ""


@move(2.5)
def personal(m: World) -> Move:
    return m.pick(w.PERSONAL), m.pick(w.DONT_KNOW), ""


@move(1.5)
def settle(m: World) -> Move:
    return m.pick(w.SETTLED), m.pick(("Okay.", "Sounds good.", "Alright.")), ""


# ------------------------------------------------------------------ needs the conversation


@move(5)
def vague(m: World) -> Move:
    said, question, _ = m.r.choice(w.VAGUE)
    return m.pick(said), question, ""


@move(40)  # nearly always follows a question
def answers_question(m: World) -> Move | None:
    if not m.turns or not m.turns[-1].reply.endswith("?") or m.kinds[-1] != "vague":
        return None
    kind = next(k for _, q, k in w.VAGUE if q == m.turns[-1].reply)
    if kind == "app":
        app, call, said = _open_app(m)
        return app, [call], said
    if kind == "song":
        song, artist = m.r.choice(w.SONGS)
        m.song, m.artist = song, artist
        return song, [("media_play", {"query": song})], f"Playing {song} by {artist}."
    if kind == "timer":
        said, seconds = w.duration(m.r)
        return (said, [("timer_set", {"seconds": seconds})],
                f"{describe_duration(seconds).capitalize()} timer, starting now.")  # fmt: skip
    topic = m.pick(w.TOPICS)
    return topic, [("web_search", {"query": topic})], f"Searching for {topic}."


@move(7)
def corrects(m: World) -> Move | None:
    """'No, I meant X': the same action with the right detail."""
    if len(m.last) != 1:
        return None
    name, args = m.last[0]
    if name == "timer_set":
        said, seconds = w.duration(m.r)
        new = {**args, "seconds": seconds}
        label = f"{args['label']} timer" if "label" in args else "timer"
        return (m.pick(w.CORRECT_NUMBER).format(said), [(name, new)],
                f"{describe_duration(seconds).capitalize()} {label}, starting now.")  # fmt: skip
    if name == "system_volume_set":
        n = m.r.choice(range(5, 101, 5))
        said = m.pick(w.CORRECT_NUMBER).format(n)
        return said, [(name, {"level": n})], f"Volume {n} percent."
    if name in ("media_youtube_search", "media_youtube_play", "web_search") and m.topic:
        topic = m.pick(w.TOPICS)
        m.topic = topic
        return (
            m.pick(w.CORRECT).format(topic),
            [(name, {"query": topic})],
            f"Searching for {topic}.",
        )
    if name in ("system_open_app", "system_quit_app"):
        app = m.pick(w.APPS)
        verb = "Opening" if "open" in name else "Closed"
        return m.pick(w.CORRECT).format(app), [(name, {"app": app})], f"{verb} {app}."
    if name == "media_play" and m.song:
        song, artist = m.r.choice(w.SONGS)
        m.song, m.artist = song, artist
        return (m.pick(w.CORRECT).format(song), [(name, {"query": song})],
                f"Playing {song} by {artist}.")  # fmt: skip
    return None


@move(15)
def elsewhere(m: World) -> Move | None:
    """'On YouTube' / 'just google it': the same thing in another place."""
    if len(m.last) != 1 or not m.topic or m.kinds[-1] not in ("youtube", "web_search"):
        return None
    if m.last[0][0] == "web_search":
        return (m.pick(("on YouTube I mean", "no, on YouTube", "search it on YouTube instead")),
                [("media_youtube_search", {"query": m.topic})],
                f"Here are YouTube results for {m.topic}.")  # fmt: skip
    return (m.pick(("just google it", "no, on Google", "search Google for it instead")),
            [("web_search", {"query": m.topic})], f"Searching for {m.topic}.")  # fmt: skip


@move(4)
def complains(m: World) -> Move | None:
    """'You didn't do it': do it again, no excuses."""
    if not m.last or m.kinds[-1] in ("cannot", "controls") or not m.turns[-1].result:
        return None
    return m.pick(w.COMPLAIN), list(m.last), m.turns[-1].result


@move(3)
def again(m: World) -> Move | None:
    if not m.last or m.kinds[-1] == "cannot" or not m.turns[-1].result:
        return None
    return (
        m.pick(("do that again", "again please", "one more time", "repeat that")),
        list(m.last),
        m.turns[-1].result,
    )


@move(5)
def more_by(m: World) -> Move | None:
    if not m.artist:
        return None
    return (m.pick(w.MORE_BY), [("media_play", {"query": m.artist, "type": "artist"})],
            f"Playing {m.artist}.")  # fmt: skip


@move(40)
def who_sings(m: World) -> Move | None:
    if not m.song or m.kinds[-1] not in ("play_song", "controls", "answers_question"):
        return None
    return m.pick(w.WHO_SINGS), f"That's {m.song} by {m.artist}.", ""


@move(50)
def close_it(m: World) -> Move | None:
    if not m.app or m.kinds[-1] not in ("open_app", "answers_question"):
        return None
    app, m.app = m.app, ""
    return m.pick(w.CLOSE_IT), [("system_quit_app", {"app": app})], f"Closed {app}."


@move(60)
def a_bit_more(m: World) -> Move | None:
    """'More' straight after a volume change."""
    if len(m.last) != 1 or m.last[0][0] != "system_volume_change":
        return None
    d = m.last[0][1]["direction"]
    n = m.r.choice(range(10, 91, 10))
    return (m.pick(("a little more", "keep going", "still not enough", "bit more", "further")),
            [("system_volume_change", {"direction": d})], f"Volume {n} percent.")  # fmt: skip


@move(7)
def why_not(m: World) -> Move | None:
    if not m.kinds or m.kinds[-1] != "cannot":
        return None
    return m.pick(("how come", "why can't you", "seriously?", "why is that")), m.pick(
        ("I just haven't learned that yet. I can help with music, apps, timers and searches.",
         "That's not something I've learned yet, sorry.")
    ), ""  # fmt: skip


@move(150)
def accepts_offer(m: World) -> Move | None:
    """Tommy offered music and the user says yes."""
    if not m.turns or not re.search(r"some music\?|relaxing\?", m.turns[-1].reply):
        return None
    return (m.pick(("yes", "yes please", "sure", "go ahead", "yeah do it", "that would be nice")),
            [("media_play", {"query": "relaxing", "type": "playlist"})], "Playing relaxing.")  # fmt: skip


CONTEXT = ["answers_question", "corrects", "elsewhere", "complains", "again", "more_by", "who_sings",
           "close_it", "a_bit_more", "why_not", "accepts_offer", "follow_up_fact"]  # fmt: skip


# ------------------------------------------------------------------ sound like real speech


def as_heard(r: random.Random, text: str) -> str:
    """Add what real speech-to-text output has: fillers, politeness, missing punctuation."""
    filler = r.random() < 0.10
    if r.random() < 0.10 and w.VERB.match(text):  # "can you play…", never "can you 4 hours"
        text = r.choice(("can you ", "could you ", "please ", "would you ")) + text
    if r.random() < 0.06:
        text = text.rstrip(".?") + r.choice((" please", " for me", " now", " thanks"))
    if filler:
        text = r.choice(("uh ", "um ", "okay ", "so ", "hey ", "alright ", "actually ")) + text
    for right, wrong in w.MISHEARD:
        if right in text.lower() and r.random() < 0.15:
            text = re.sub(re.escape(right), wrong, text, flags=re.I)
    if r.random() < 0.75:
        text = text[:1].upper() + text[1:]
        if text[-1] not in ".?!":
            text += (
                "?"
                if re.match(r"(?i)(what|who|how|why|when|where|can|could|is|will)\b", text)
                else "."
            )
    else:
        text = text.lower().rstrip(".?")
    return text


# ------------------------------------------------------------------ keep the exam secret


def plain(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def exam_sentences() -> list[str]:
    convs = yaml.safe_load((REPO_ROOT / "evals" / "conversations.yaml").read_text())
    said = [t["say"] for c in convs["conversations"] for t in c["turns"]]
    return sorted({plain(t) for t in [*said, *(c.text for c in load_cases())]})


class Exam:
    """Is this sentence (nearly) in the evals? One- and two-word ones only count if equal."""

    def __init__(self) -> None:
        self._texts = exam_sentences()
        self._seen: dict[str, bool] = {}

    def __contains__(self, text: str) -> bool:
        p = plain(text)
        if p not in self._seen:
            self._seen[p] = p in self._texts or (
                len(p.split()) > 2 and bool(difflib.get_close_matches(p, self._texts, 1, 0.88))
            )
        return self._seen[p]


# ------------------------------------------------------------------ putting it together


def conversation(r: random.Random, exam: Exam, rejected: Counter[str]) -> list[dict[str, object]]:
    m = World(r)
    date = w.date(r)
    out: list[dict[str, object]] = []
    for _ in range(r.choice((1, 2, 3, 4, 5, 6))):
        for _ in range(50):
            # Half the time, say something that depends on the conversation: that's what
            # general models get wrong, and chance alone would make it rare.
            pool = CONTEXT if m.turns and r.random() < 0.5 else list(MOVES)
            kind = r.choices(pool, [MOVES[k][0] for k in pool])[0]
            got = MOVES[kind][1](m)
            if got is None:
                continue
            user = as_heard(r, got[0])
            if user in exam or got[0] in exam:
                rejected[plain(got[0])] += 1
                continue
            break
        else:
            continue
        _, reply, result = got
        calls = [] if isinstance(reply, str) else reply
        text = reply if isinstance(reply, str) else write_calls(reply)
        out.append({"kind": kind, "date": date, "history": [asdict(t) for t in m.turns[-6:]],
                    "user": user, "reply": text})  # fmt: skip
        m.turns.append(Turn(user, text, result, calls))
        m.kinds.append(kind)
        if calls:
            m.last = calls
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--examples", type=int, default=6000)
    p.add_argument("--seed", type=int, default=7)
    a = p.parse_args()
    r = random.Random(a.seed)
    exam, rejected = Exam(), Counter[str]()

    rows: list[dict[str, object]] = []
    seen: set[str] = set()
    valid_from = int(a.examples * 0.95)
    split = 0
    while len(rows) < a.examples:
        # Whole conversations go to one side, so validation isn't a copy of training.
        if not split and len(rows) >= valid_from:
            split = len(rows)
        for row in conversation(r, exam, rejected):
            key = json.dumps([row["history"], row["user"]])
            if key not in seen:
                seen.add(key)
                rows.append(row)
    train, valid = rows[:split], rows[split:]
    r.shuffle(train)

    OUT.mkdir(parents=True, exist_ok=True)
    for name, part in (("train", train), ("valid", valid)):
        (OUT / f"{name}.jsonl").write_text(
            "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in part)
        )
    print(f"{len(train)} training and {len(valid)} validation examples in {OUT}")
    print(f"thrown away for being too close to the evals: {sum(rejected.values())}")
    print("by kind:", dict(Counter(str(x["kind"]) for x in train).most_common()))


if __name__ == "__main__":
    main()
