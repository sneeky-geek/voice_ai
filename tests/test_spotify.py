"""Spotify play logic with a fake Web API: no network, no account."""

from __future__ import annotations

from typing import Any

import pytest

from tommy.skills import macos, media
from tommy.skills.base import SkillContext
from tommy.skills.media import PlayArgs, media_play
from tommy.skills.spotify import SpotifyAPI, SpotifyError


class FakeAPI:
    def __init__(self, hits: dict[str, dict[str, Any]] | None = None) -> None:
        self.hits = hits or {}
        self.plays: list[dict[str, Any]] = []
        self.context_error: SpotifyError | None = None
        self.searches: list[tuple[str, str]] = []

    def computer_device(self) -> str:
        return "mac"

    def search(self, query: str, kind: str) -> dict[str, Any] | None:
        self.searches.append((query, kind))
        return self.hits.get(kind)

    def user_id(self) -> str:
        return "me"

    def liked_track_uris(self, limit: int = 50) -> list[str]:
        return ["spotify:track:a", "spotify:track:b"]

    def play(self, device_id: str, **kw: Any) -> None:
        if kw.get("context_uri", "").endswith(":collection") and self.context_error:
            raise self.context_error
        self.plays.append({"device": device_id, **kw})


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> FakeAPI:
    fake = FakeAPI()
    monkeypatch.setattr(media, "_spotify_api", fake)
    monkeypatch.setattr(SpotifyAPI, "configured", staticmethod(lambda: True))
    return fake


TRACK = {"type": "track", "uri": "spotify:track:1", "name": "Blinding Lights",
         "artists": [{"name": "The Weeknd"}]}  # fmt: skip
PLAYLIST = {"type": "playlist", "uri": "spotify:playlist:9", "name": "Lofi Beats"}


async def test_song_plays_by_uri(api: FakeAPI) -> None:
    api.hits = {"track": TRACK}
    r = await media_play(PlayArgs(query="blinding lights", artist="the weeknd"), SkillContext())
    assert r.ok and r.speech == "Playing Blinding Lights by The Weeknd."
    assert api.plays == [{"device": "mac", "uris": ["spotify:track:1"], "shuffle": None}]
    assert api.searches[0] == ("track:blinding lights artist:the weeknd", "track")


async def test_playlist_plays_as_context(api: FakeAPI) -> None:
    api.hits = {"playlist": PLAYLIST}
    r = await media_play(PlayArgs(query="lo-fi", type="playlist"), SkillContext())
    assert r.ok
    assert api.plays[0]["context_uri"] == "spotify:playlist:9"


async def test_liked_songs_use_collection_context(api: FakeAPI) -> None:
    r = await media_play(PlayArgs(query="liked songs", type="library"), SkillContext())
    assert r.ok
    assert api.plays[0]["context_uri"] == "spotify:user:me:collection"


async def test_liked_songs_fall_back_to_track_list(api: FakeAPI) -> None:
    api.context_error = SpotifyError(400, "bad context")
    r = await media_play(PlayArgs(query="liked songs", type="library"), SkillContext())
    assert r.ok
    assert api.plays[0]["uris"] == ["spotify:track:a", "spotify:track:b"]


async def test_premium_error_is_explained(api: FakeAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: Any, **__: Any) -> None:
        raise SpotifyError(403, "Premium required", "PREMIUM_REQUIRED")

    api.hits = {"track": TRACK}
    monkeypatch.setattr(api, "play", refuse)
    r = await media_play(PlayArgs(query="blinding lights"), SkillContext())
    assert not r.ok and "Premium" in r.speech


async def test_not_found(api: FakeAPI) -> None:
    r = await media_play(PlayArgs(query="zzzz"), SkillContext())
    assert not r.ok and "couldn't find" in r.speech


async def test_not_connected_opens_search(monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[tuple[str, ...]] = []

    async def fake_run(*cmd: str) -> str:
        opened.append(cmd)
        return ""

    monkeypatch.setattr(SpotifyAPI, "configured", staticmethod(lambda: False))
    monkeypatch.setattr(macos, "run", fake_run)
    r = await media_play(PlayArgs(query="blinding lights"), SkillContext())
    assert not r.ok and "connect" in r.speech
    assert opened == [("open", "spotify:search:blinding%20lights")]


async def test_artist_repeated_in_query_is_removed(api: FakeAPI) -> None:
    api.hits = {"track": TRACK}
    args = PlayArgs(query="Blinding Lights by The Weeknd", artist="The Weeknd")
    await media_play(args, SkillContext())
    assert api.searches[0] == ("track:Blinding Lights artist:The Weeknd", "track")


def _track(name: str, artist: str) -> dict[str, object]:
    return {"name": name, "artists": [{"name": artist}]}


def test_the_best_match_by_name_wins_over_spotifys_first_result() -> None:
    from tommy.skills.spotify import best_match

    # What Spotify really returned for "blinding lights" (Starboy first with limit=1).
    results = [_track("Starboy", "The Weeknd"), _track("Blinding Lights - slowed", "Slawd"),
               _track("Blinding Lights", "The Weeknd"),
               _track("Blinding Lights", "Loi")]  # fmt: skip
    assert best_match(results, "blinding lights") == results[2]
    assert best_match(results, "track:Blinding Lights artist:The Weeknd") == results[2]
    assert best_match(results, "blinding lights slowed") == results[1]  # asked for it
    assert best_match(results, "something new") == results[0]  # no match: Spotify's order
    assert best_match([], "x") is None
