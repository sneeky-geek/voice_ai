"""Writes the training examples: simulated conversations with the right reply to each line.

    uv run python -m training.make_data            # training/data/{train,valid}.jsonl

A pretend user says things ("moves"); each move knows what Tommy should do, given what
just happened. Every user line becomes one example: the conversation so far -> the reply.
Anything close to a sentence in the evals is thrown away, so the evals stay a fair exam.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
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
from tommy.session import format_now
from tommy.timers import describe_duration, left
from tommy.when import parse_when, say_when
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
    now: dt.datetime = dt.datetime(2026, 12, 18, 10)
    notes: list[tuple[str, str]] = field(default_factory=list)  # (note, words that find it)
    lists: dict[str, list[str]] = field(default_factory=dict)
    list_said: str = ""  # the last list, as the user named it
    added: tuple[str, str] | None = None  # what "delete that" would remove: (what, text)
    reminders: list[str] = field(default_factory=list)
    reminder: tuple[str, str, str] | None = None  # the last one: (task, day, time)
    asked_when: str = ""  # a task still waiting for its time
    timers: list[tuple[str, int]] = field(default_factory=list)  # running: (label, seconds)
    playing: str = ""  # what Spotify is doing, as in the "Now:" line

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
    if name in ("media_next", "media_previous"):
        m.song = m.artist = ""  # a different song now, and nobody knows which
    return m.pick(phrases), [(name, dict(args))], said


@move(1.5)
def film_song(m: World) -> Move:
    film = m.pick(w.FILMS)
    m.artist = m.song = ""
    return (m.pick(w.FILM_SONG).format(film), [("media_play", {"query": f"{film} soundtrack"})],
            f"Playing {film} soundtrack.")  # fmt: skip


@move(1.5)
def watch_recent(m: World) -> Move:
    said, query = m.r.choice(w.RECENT)
    m.topic = query
    return (m.pick(w.WATCH_RECENT).format(said), [("media_youtube_play", {"query": query})],
            f"Playing {query} on YouTube.")  # fmt: skip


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
        m.timers.append((label, seconds))
        return (phrase.format(said), [("timer_set", {"length": said, "label": label})],
                f"{describe_duration(seconds).capitalize()} {label} timer, starting now.")  # fmt: skip
    m.timers.append(("", seconds))
    return (m.pick(w.TIMER).format(said), [("timer_set", {"length": said})],
            f"{describe_duration(seconds).capitalize()} timer, starting now.")  # fmt: skip


def _timer_name(label: str) -> str:
    return f"{label} timer" if label else "timer"


@move(12)
def cancel_timer(m: World) -> Move | None:
    """'Cancel the timer': the latest one, one by name, or all of them."""
    if not m.timers:
        if m.turns and m.r.random() < 0.03:
            return m.pick(w.TIMER_CANCEL), [("timer_cancel", {})], "There's no timer running."
        return None
    label, seconds = m.timers[-1]
    if len(m.timers) > 1 and m.r.random() < 0.3:
        n = len(m.timers)
        m.timers = []
        return (m.pick(w.TIMER_CANCEL_ALL), [("timer_cancel", {"all": True})],
                f"Cancelled all {n} timers.")  # fmt: skip
    named = [t for t in m.timers if t[0]]
    if named and m.r.random() < 0.5:
        label, seconds = m.r.choice(named)
        m.timers.remove((label, seconds))
        return (m.pick(w.TIMER_CANCEL_NAMED).format(label), [("timer_cancel", {"label": label})],
                f"Cancelled your {describe_duration(seconds)} {label} timer.")  # fmt: skip
    m.timers.pop()
    return (m.pick(w.TIMER_CANCEL), [("timer_cancel", {})],
            f"Cancelled your {describe_duration(seconds)} {_timer_name(label)}.")  # fmt: skip


@move(10)
def timer_left(m: World) -> Move | None:
    """'How long is left?' Just started, so about the whole length."""
    if not m.timers:
        return None
    named = [t for t in m.timers if t[0]]
    if named and m.r.random() < 0.4:
        label, seconds = m.r.choice(named)
        return (m.pick(w.TIMER_LEFT_NAMED).format(label), [("timer_show", {"label": label})],
                f"{left(seconds).capitalize()} left on your {label} timer.")  # fmt: skip
    said = " ".join(f"{left(s).capitalize()} left on your {_timer_name(lb)}."
                    for lb, s in sorted(m.timers, key=lambda t: t[1])[:3])  # fmt: skip
    return m.pick(w.TIMER_LEFT), [("timer_show", {})], said


@move(8)
def change_timer(m: World) -> Move | None:
    """'Change the pasta timer to 12 minutes': replaces it, never a second timer."""
    if not m.timers:
        return None
    said, seconds = w.duration(m.r)
    named = [t for t in m.timers if t[0]]
    if named and m.r.random() < 0.6:
        old = m.r.choice(named)
        label = old[0]
        m.timers[m.timers.index(old)] = (label, seconds)
        return (m.pick(w.TIMER_CHANGE_NAMED).format(label, said),
                [("timer_set", {"length": said, "label": label})],
                f"Changed your {label} timer to {describe_duration(seconds)}.")  # fmt: skip
    label = m.timers[-1][0]
    m.timers[-1] = (label, seconds)
    return (m.pick(w.TIMER_CHANGE).format(said), [("timer_set", {"length": said})],
            f"Changed your {_timer_name(label)} to {describe_duration(seconds)}.")  # fmt: skip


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


@move(3)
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


@move(2)
def obscure_fact(m: World) -> Move:
    """A year and a name: search, because a small model would make up an answer."""
    said, query = w.obscure(m.r)
    m.topic = query
    return said, [("web_search", {"query": query})], f"Searching for {query}."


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


@move(1.5)
def personal(m: World) -> Move:
    return m.pick(w.PERSONAL), m.pick(w.DONT_KNOW), ""


@move(1.5)
def lookup(m: World) -> Move:
    """'Where did I leave my keys?': a note may know. Look, and say so if not."""
    said, about = m.r.choice(w.LOOKUP)
    return (
        said,
        [("note_show", {"what": "notes", "about": about})],
        f"You have no notes about {about}.",
    )


@move(1.5)
def settle(m: World) -> Move:
    return m.pick(w.SETTLED), m.pick(("Okay.", "Sounds good.", "Alright.")), ""


# ------------------------------------------------------------------ needs the conversation


@move(5)
def vague(m: World) -> Move:
    said, question, _ = m.r.choice(w.VAGUE)
    return m.pick(said), question, ""


@move(55)  # nearly always follows a question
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
        m.timers.append(("", seconds))
        return (said, [("timer_set", {"length": said})],
                f"{describe_duration(seconds).capitalize()} timer, starting now.")  # fmt: skip
    topic = m.pick(w.TOPICS)
    return topic, [("web_search", {"query": topic})], f"Searching for {topic}."


@move(10)
def corrects(m: World) -> Move | None:
    """'No, I meant X': the same action with the right detail."""
    if len(m.last) != 1:
        return None
    name, args = m.last[0]
    if name == "timer_set":
        said, seconds = w.duration(m.r)
        length = said
        unit = re.search(r"\b(second|minute|hour)s?$", str(args["length"]))
        if unit and m.r.random() < 0.4:  # "make it 15": the unit is the one from before
            n = m.r.choice(range(2, 9) if unit[1] == "hour" else range(2, 60))
            said = str(n) if m.r.random() < 0.5 else w.number(n)
            length = f"{said} {unit[1]}s"
            seconds = n * {"second": 1, "minute": 60, "hour": 3600}[unit[1]]
        new = {**args, "length": length}
        label = str(args.get("label", ""))
        if m.timers:  # the correction replaces the timer it corrects
            m.timers[-1] = (label, seconds)
        return (m.pick(w.CORRECT_NUMBER).format(said), [(name, new)],
                f"Changed your {_timer_name(label)} to {describe_duration(seconds)}.")  # fmt: skip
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


@move(25)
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


def _saves(m: World) -> bool:
    """Doing it again would save or delete something twice."""
    return any(name in ("note_add", "list_add", "reminder_add", "note_remove", "note_start", "timer_cancel")
               for name, _ in m.last)  # fmt: skip


@move(4)
def complains(m: World) -> Move | None:
    """'You didn't do it': do it again, no excuses."""
    if not m.last or m.kinds[-1] in ("cannot", "controls") or not m.turns[-1].result or _saves(m):
        return None
    return m.pick(w.COMPLAIN), list(m.last), m.turns[-1].result


@move(10)
def wrong_song(m: World) -> Move | None:
    """Music is playing and it's the wrong one: stop it, don't skip ahead."""
    if not m.last or m.last[-1][0] != "media_play":
        return None
    return m.pick(w.WRONG_SONG), [("media_pause", {})], "Paused."


@move(60)
def half_done(m: World) -> Move | None:
    """After two requests, 'you didn't do X' means X only, not both again."""
    if not m.kinds or m.kinds[-1] not in ("two_things", "two_apps") or len(m.last) != 2:
        return None
    name, args = m.r.choice(m.last)
    what, said = {
        "system_open_app": ("open {app}", "Opening {app}."),
        "web_open_url": ("open {url}", "Opening {url}."),
        "web_search": ("search for {query}", "Searching for {query}."),
        "media_youtube_search": ("look up {query} on YouTube", "Here are YouTube results for {query}."),
        "media_play": ("play {query}", "Playing {query}."),
    }.get(name, ("", ""))  # fmt: skip
    if not what:
        return None
    return m.pick(w.NOT_DONE).format(what.format(**args)), [(name, args)], said.format(**args)


@move(3)
def again(m: World) -> Move | None:
    if not m.last or m.kinds[-1] == "cannot" or not m.turns[-1].result or _saves(m):
        return None
    return (
        m.pick(("do that again", "again please", "one more time", "repeat that")),
        list(m.last),
        m.turns[-1].result,
    )


@move(8)
def more_by(m: World) -> Move | None:
    if not m.artist:
        return None
    return (m.pick(w.MORE_BY), [("media_play", {"query": m.artist, "type": "artist"})],
            f"Playing {m.artist}.")  # fmt: skip


@move(70)
def who_sings(m: World) -> Move | None:
    if not m.song or m.kinds[-1] not in ("play_song", "controls", "answers_question"):
        return None
    return m.pick(w.WHO_SINGS), f"That's {m.song} by {m.artist}.", ""


@move(60)
def which_album(m: World) -> Move | None:
    if m.song not in w.ALBUM_OF or m.kinds[-1] not in (
        "play_song",
        "answers_question",
        "who_sings",
    ):
        return None
    return m.pick(w.WHICH_ALBUM), f"It's on {w.ALBUM_OF[m.song]} by {m.artist}.", ""


@move(70)
def close_it(m: World) -> Move | None:
    if not m.app or m.kinds[-1] not in ("open_app", "answers_question"):
        return None
    app, m.app = m.app, ""
    return m.pick(w.CLOSE_IT), [("system_quit_app", {"app": app})], f"Closed {app}."


@move(110)
def a_bit_more(m: World) -> Move | None:
    """'More' straight after a volume change."""
    if len(m.last) != 1 or m.last[0][0] != "system_volume_change":
        return None
    d = m.last[0][1]["direction"]
    n = m.r.choice(range(10, 91, 10))
    return (m.pick(("a little more", "keep going", "still not enough", "bit more", "further")),
            [("system_volume_change", {"direction": d})], f"Volume {n} percent.")  # fmt: skip


@move(12)
def why_not(m: World) -> Move | None:
    if not m.kinds or m.kinds[-1] != "cannot":
        return None
    return m.pick(("how come", "why can't you", "seriously?", "why is that")), m.pick(
        ("I just haven't learned that yet. I can help with music, apps, timers, notes and searches.",
         "That's not something I've learned yet, sorry.")
    ), ""  # fmt: skip


@move(250)
def accepts_offer(m: World) -> Move | None:
    """Tommy offered music and the user says yes."""
    if not m.turns or not re.search(r"some music\?|relaxing\?", m.turns[-1].reply):
        return None
    return (m.pick(("yes", "yes please", "sure", "go ahead", "yeah do it", "that would be nice")),
            [("media_play", {"query": "relaxing", "type": "playlist"})], "Playing relaxing.")  # fmt: skip


# ------------------------------------------------------------------ notes, lists, reminders


def _first_words(text: str) -> str:
    return " ".join(text.split()[:4])


def _read(entries: list[str]) -> str:
    return ". ".join(e[:1].upper() + e[1:] for e in entries[:4]) + "."


@move(3)
def note_add(m: World) -> Move:
    note, about = m.r.choice(w.NOTES)
    m.notes.append((note, about))
    m.added = ("notes", note)
    return (
        m.pick(w.NOTE_ADD).format(note),
        [("note_add", {"starts_with": _first_words(note)})],
        "Noted.",
    )


@move(1.5)
def show_notes(m: World) -> Move:
    said = _read([n for n, _ in m.notes]) if m.notes else "You have no notes."
    return m.pick(w.NOTE_LIST), [("note_show", {"what": "notes"})], said


@move(25)
def recall_note(m: World) -> Move | None:
    """A note from earlier in the conversation: look it up, don't answer from memory."""
    if not m.notes:
        return None
    note, about = m.r.choice(m.notes)
    return (m.pick(w.NOTE_RECALL).format(about), [("note_show", {"what": "notes", "about": about})],
            _read([note]))  # fmt: skip


@move(40)
def undo(m: World) -> Move | None:
    """'Delete that' straight after adding something."""
    if not m.added or not set(m.kinds[-1:]) & {
        "note_add",
        "list_add",
        "list_more",
        "remind",
        "gives_time",
    }:
        return None
    what, text = m.added
    m.added = None
    if what == "reminders":
        m.reminders.remove(text)
        return m.pick(w.NOTE_UNDO), [("note_remove", {"what": what})], f"Ticked off {text}."
    if what == "notes":
        m.notes = [n for n in m.notes if n[0] != text]
    else:
        m.lists = {k: [i for i in v if i != text] for k, v in m.lists.items()}
    return (
        m.pick(w.NOTE_UNDO),
        [("note_remove", {"what": what})],
        f"Removed {text[:1].upper() + text[1:]}.",
    )


@move(10)
def delete_note(m: World) -> Move | None:
    if not m.notes:
        return None
    note, about = m.r.choice(m.notes)
    m.notes.remove((note, about))
    return (m.pick(w.NOTE_DELETE).format(about), [("note_remove", {"what": "notes", "about": about})],
            f"Removed {note[:1].upper() + note[1:]}.")  # fmt: skip


@move(3)
def list_add(m: World) -> Move:
    name = m.r.choice(list(w.LIST_ITEMS))
    said = m.pick(w.LIST_SAID[name])
    items = m.r.sample(w.LIST_ITEMS[name], m.r.choice((1, 1, 2, 3)))
    spoken = items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]
    m.lists.setdefault(name, []).extend(items)
    m.list_said, m.added = said, ("list", items[-1])
    phrases = w.LIST_ADD + (w.ADD_SHOPPING if name == "shopping" else [])
    return (m.pick(phrases).format(i=spoken, l=said), [("list_add", {"items": spoken, "list": said})],
            f"Added {' and '.join(items)}.")  # fmt: skip


@move(60)
def list_more(m: World) -> Move | None:
    """'And some butter': the same list as a moment ago."""
    if m.kinds[-1:] not in (["list_add"], ["list_more"]):
        return None
    name = {"grocery": "shopping", "to-do": "to do"}.get(m.list_said, m.list_said)
    left = [i for i in w.LIST_ITEMS[name] if i not in m.lists.get(name, [])]
    if not left:
        return None
    item = m.pick(left)
    m.lists[name].append(item)
    m.added = ("list", item)
    return (m.pick(w.LIST_MORE).format(item), [("list_add", {"items": item, "list": m.list_said})],
            f"Added {item}.")  # fmt: skip


@move(12)
def list_got(m: World) -> Move | None:
    have = [(k, i) for k, v in m.lists.items() for i in v]
    if not have:
        return None
    name, item = m.r.choice(have)
    m.lists[name].remove(item)
    phrases = w.LIST_GOT + (w.GOT_SHOPPING if name == "shopping" else [])
    return (m.pick(phrases).format(item), [("note_remove", {"what": "list", "about": item})],
            f"Removed {item}.")  # fmt: skip


@move(1.5)
def list_show(m: World) -> Move:
    name = m.r.choice(list(w.LIST_ITEMS))
    if name == "shopping" and m.r.random() < 0.3:
        said, spoken = m.pick(w.SHOW_SHOPPING), "shopping"
    else:
        spoken = m.pick(w.LIST_SAID[name])
        said = m.pick(w.LIST_SHOW).format(spoken)
    items = m.lists.get(name, [])
    return (said, [("note_show", {"what": "list", "about": spoken})],
            _read(items) if items else f"Your {name} list is empty.")  # fmt: skip


def _when(m: World) -> tuple[str, str, str]:
    """(the words, the day, the time): 'tomorrow at 9', or 'this evening' with no time."""
    if m.r.random() < 0.25:
        return m.pick(w.PART_OF_DAY), "", ""
    hour = m.r.choice(range(1, 12))
    time = m.pick(
        (f"at {hour}", f"at {hour} am", f"at {hour} pm", f"at {hour}:30", f"at {w.number(hour)}")
    )
    if m.r.random() < 0.2:
        return time, "", time
    day = m.pick(w.DAYS)
    return f"{day} {time}", day, time


def _okay(m: World, when: str) -> str:
    due = parse_when(when, m.now)
    return f"Okay, {say_when(due, m.now)}." if due else "Sorry, what day and time was that?"


def _remind(m: World, task: str, when: str, day: str, time: str) -> list[Call]:
    if m.reminder and m.reminder[0] == task:  # changed, not added
        m.reminders.remove(task[:1].upper() + task[1:])
    m.reminders.append(task[:1].upper() + task[1:])
    m.reminder = (task, day, time)
    m.added = ("reminders", task[:1].upper() + task[1:])
    return [("reminder_add", {"task": task, "when": when})]


@move(3)
def remind(m: World) -> Move:
    task = m.pick(w.TASKS)
    when, day, time = _when(m)
    return (
        m.pick(w.REMIND).format(t=task, w=when),
        _remind(m, task, when, day, time),
        _okay(m, when),
    )


@move(1.5)
def remind_no_time(m: World) -> Move:
    task = m.pick(w.TASKS)
    m.asked_when = task
    return (
        m.pick(w.REMIND_NO_TIME).format(task),
        [("reminder_add", {"task": task})],
        "When should I remind you?",
    )


@move(90)
def gives_time(m: World) -> Move | None:
    """The answer to 'When should I remind you?'."""
    if not m.asked_when or m.kinds[-1:] != ["remind_no_time"]:
        return None
    task, m.asked_when = m.asked_when, ""
    when, day, time = _when(m)
    return when, _remind(m, task, when, day, time), _okay(m, when)


@move(30)
def moves_reminder(m: World) -> Move | None:
    """'Sorry, 8' or 'make it Friday' straight after a reminder: the same task, a new time."""
    if not m.reminder or m.kinds[-1:] not in (["remind"], ["gives_time"]):
        return None
    task, day, time = m.reminder
    if day and time and m.r.random() < 0.6:
        hour = m.r.choice(range(1, 12))
        ampm = re.search(r" [ap]m$", time)
        said = m.pick((str(hour), w.number(hour), f"{hour} {'pm' if m.r.random() < 0.5 else 'am'}"))
        new_time = f"at {said}" if said.endswith("m") or not ampm else f"at {said}{ampm[0]}"
        when = f"{day} {new_time}"
        return (
            m.pick(w.CORRECT_NUMBER).format(said),
            _remind(m, task, when, day, new_time),
            _okay(m, when),
        )
    new_day = m.pick([d for d in w.DAYS if d != day])
    when = f"{new_day} {time}".strip()
    return m.pick(w.NEW_DAY).format(new_day), _remind(m, task, when, new_day, time), _okay(m, when)


@move(1.5)
def show_reminders(m: World) -> Move:
    said = _read(m.reminders) if m.reminders else "You have no reminders."
    return m.pick(w.REMINDER_SHOW), [("note_show", {"what": "reminders"})], said


@move(1)
def reminder_done(m: World) -> Move:
    task = m.pick(w.TASKS)
    done = task[:1].upper() + task[1:]
    if done in m.reminders:
        m.reminders.remove(done)
    return (m.pick(w.REMINDER_DONE).format(task), [("note_remove", {"what": "reminders", "about": task})],
            f"Ticked off {done}.")  # fmt: skip


@move(2)
def note_start(m: World) -> Move:
    """Dictation. Tommy saves what follows without the model, until the user says done."""
    return (
        m.pick(w.NOTE_START),
        [("note_start", {})],
        "Taking notes. I'll stay quiet until you say done.",
    )


@move(80)
def read_back(m: World) -> Move | None:
    if m.kinds[-1:] != ["dictated"]:
        return None
    return m.pick(w.READ_BACK), [("note_show", {"what": "notes"})], _read(m.r.sample(w.DICTATED, 3))


CONTEXT = ["answers_question", "corrects", "elsewhere", "complains", "wrong_song", "half_done", "again", "more_by", "who_sings", "which_album",
           "close_it", "a_bit_more", "why_not", "accepts_offer", "follow_up_fact", "recall_note", "undo", "delete_note", "list_more",
           "list_got", "gives_time", "moves_reminder", "read_back", "cancel_timer", "timer_left", "change_timer", "whats_playing"]  # fmt: skip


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


# ------------------------------------------------------------------ what is going on


def now_of(m: World) -> str:
    """The "Now:" line the app would add, from what has happened in this conversation."""
    timers = [(f"{label} timer" if label else "timer", left(s)) for label, s in m.timers][-3:]
    return format_now(m.playing, timers, {k: v for k, v in m.lists.items() if v})


def _some_song(m: World, artist: str = "") -> str:
    songs = [s for s in w.SONGS if s[1] == artist] or w.SONGS
    song, by = m.r.choice(songs)
    return f"{song} by {by}"


def follow_playback(m: World, calls: list[Call]) -> None:
    """What Spotify would be doing after these actions."""
    for name, _ in calls:
        if name == "media_play":
            m.playing = "playing " + (
                f"{m.song} by {m.artist}" if m.song else _some_song(m, m.artist)
            )
        elif name == "media_pause" and m.playing:
            m.playing = "paused " + m.playing.split(" ", 1)[1]
        elif name == "media_resume" and m.playing:
            m.playing = "playing " + m.playing.split(" ", 1)[1]
        elif name in ("media_next", "media_previous"):
            m.playing = "playing " + _some_song(m)


def before_we_spoke(m: World) -> None:
    """Things already going on when the conversation starts: only the "Now:" line says so."""
    if m.r.random() < 0.3:
        m.playing = m.r.choice(("playing ", "playing ", "paused ")) + _some_song(m)
    if m.r.random() < 0.15:
        label = m.r.choice(["", "", *(label for label, _ in w.REMINDERS)])
        m.timers.append((label, m.r.choice((60, 180, 300, 540, 600, 1200, 2700))))
    if m.r.random() < 0.15:
        m.lists["shopping"] = m.r.sample(w.LIST_ITEMS["shopping"], m.r.choice((1, 2, 3, 5)))


@move(6)
def whats_playing(m: World) -> Move | None:
    """'What song is this?': the answer is in the "Now:" line."""
    if not m.playing:
        return None
    state, song = m.playing.split(" ", 1)
    reply = f"That's {song}." if state == "playing" else f"It's paused on {song}."
    return m.pick(w.NOW_SONG + w.WHO_SINGS), reply, ""


@move(5)
def whats_on_the_list(m: World) -> Move | None:
    items = m.lists.get("shopping")
    if not items:
        return None
    return (m.pick(w.NOW_LIST), [("note_show", {"what": "list", "about": "shopping"})],
            ". ".join(items[:4]) + ".")  # fmt: skip


@move(6)
def asks_history(m: World) -> Move:
    """'What was that song earlier?': things done before this conversation, from the log."""
    at = f"{m.r.choice(range(1, 13))}:{m.r.choice(('05', '15', '30', '42', '50'))} {m.r.choice(('AM', 'PM'))}"
    kind = m.r.choice(("song", "song", "video", "search", "any"))
    if kind == "song":
        return (m.pick(w.HISTORY_SONG), [("assistant_history", {"about": "song"})],
                f"At {at}, I played {_some_song(m)}.")  # fmt: skip
    topic = m.pick(w.TOPICS)
    if kind == "video":
        return (m.pick(w.HISTORY_VIDEO), [("assistant_history", {"about": "video"})],
                f"At {at}, I searched YouTube for {topic}.")  # fmt: skip
    if kind == "search":
        return (m.pick(w.HISTORY_SEARCH), [("assistant_history", {"about": "search"})],
                f"At {at}, I searched for {topic}.")  # fmt: skip
    return (m.pick(w.HISTORY_ANY), [("assistant_history", {})],
            f"At {at}, I played {_some_song(m)}. At {at}, I searched for {topic}.")  # fmt: skip


# ------------------------------------------------------------------ putting it together


def conversation(r: random.Random, exam: Exam, rejected: Counter[str]) -> list[dict[str, object]]:
    m = World(r)
    date = w.date(r)
    m.now = dt.datetime.strptime(date, "%A, %d %B %Y").replace(hour=10)
    before_we_spoke(m)
    out: list[dict[str, object]] = []
    for _ in range(r.choice((1, 2, 3, 4, 5, 6))):
        for _ in range(50):
            # Half the time, say something that depends on the conversation: that's what
            # general models get wrong, and chance alone would make it rare.
            pool = CONTEXT if m.turns and r.random() < 0.5 else list(MOVES)
            kind = r.choices(pool, [MOVES[k][0] for k in pool])[0]
            before = {
                k: copy.deepcopy(v) for k, v in vars(m).items() if k not in ("r", "turns", "kinds")
            }
            now = now_of(m)  # what the app would tell the model, before this turn
            got = MOVES[kind][1](m)
            if got is None:
                continue
            user = as_heard(r, got[0])
            if user in exam or got[0] in exam:
                rejected[plain(got[0])] += 1
                for k, v in before.items():  # it was never said
                    setattr(m, k, v)
                continue
            break
        else:
            continue
        _, reply, result = got
        calls = [] if isinstance(reply, str) else reply
        text = reply if isinstance(reply, str) else write_calls(reply)
        out.append({"kind": kind, "date": date, "history": [asdict(t) for t in m.turns[-6:]],
                    "user": user, "reply": text, "now": now})  # fmt: skip
        follow_playback(m, calls)
        m.turns.append(Turn(user, text, result, calls))
        m.kinds.append(kind)
        if calls:
            m.last = calls
        if kind == "note_start" and r.random() < 0.8:
            # The dictated lines never reach the model; Tommy only tells it how it ended.
            n = r.choice((1, 2, 3, 4))
            m.turns.append(
                Turn(as_heard(r, r.choice(w.FINISH)), f"Saved {n} point{'s' * (n > 1)}.")
            )
            m.kinds.append("dictated")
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
