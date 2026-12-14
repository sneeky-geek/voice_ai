"""Spotify and YouTube skills.

Spotify (ADR 0002): playback is controlled through the desktop app with AppleScript.
Finding *what* to play ("blinding lights by the weeknd" -> a track URI) uses the
Spotify Web API search endpoint with app-only credentials (client ID + secret, no
user login). Without credentials Tommy falls back to opening Spotify's search page.

YouTube: yt-dlp looks up the top search result (no API key), then Chrome opens it.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
import urllib.parse
import urllib.request
from typing import Any, Literal

from pydantic import Field

from tommy.intents import Intent
from tommy.secrets import get_secret
from tommy.skills import macos
from tommy.skills.base import NoArgs, Skill, SkillArgs, SkillContext, SkillResult

log = logging.getLogger(__name__)

SPOTIFY = "Spotify"

# ----------------------------------------------------------------------------- Spotify


async def _spotify(command: str) -> str:
    return await macos.osascript(f'tell application "{SPOTIFY}" to {command}')


async def _spotify_play_uri(uri: str) -> None:
    # Launching Spotify takes a moment; retry until it accepts the command.
    for attempt in range(10):
        try:
            await _spotify(f"play track {macos.applescript_string(uri)}")
            return
        except macos.CommandError:
            if attempt == 9:
                raise
            await asyncio.sleep(0.5)


class SpotifySearch:
    """Spotify Web API search with the client-credentials flow (app token, no user login)."""

    _TOKEN_URL = "https://accounts.spotify.com/api/token"
    _SEARCH_URL = "https://api.spotify.com/v1/search"

    def __init__(self) -> None:
        self._token: str | None = None
        self._expires = 0.0

    @staticmethod
    def configured() -> bool:
        return bool(get_secret("spotify_client_id") and get_secret("spotify_client_secret"))

    def _get_token(self) -> str:
        if self._token and time.time() < self._expires - 60:
            return self._token
        creds = f"{get_secret('spotify_client_id')}:{get_secret('spotify_client_secret')}"
        req = urllib.request.Request(
            self._TOKEN_URL,
            data=b"grant_type=client_credentials",
            headers={"Authorization": "Basic " + base64.b64encode(creds.encode()).decode()},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            body = json.load(resp)
        self._token = str(body["access_token"])
        self._expires = time.time() + float(body["expires_in"])
        return self._token

    def _search(self, query: str, kind: str) -> dict[str, Any] | None:
        params = urllib.parse.urlencode({"q": query, "type": kind, "limit": 1})
        req = urllib.request.Request(
            f"{self._SEARCH_URL}?{params}",
            headers={"Authorization": f"Bearer {self._get_token()}"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            items = json.load(resp)[f"{kind}s"]["items"]
        return items[0] if items and items[0] else None

    async def find(self, query: str, kind: str) -> dict[str, Any] | None:
        return await asyncio.to_thread(self._search, query, kind)


_search = SpotifySearch()


class PlayArgs(SkillArgs):
    query: str = Field(description="What to play: song, artist, album or playlist name/mood")
    artist: str | None = Field(default=None, description="Artist, if the user named one")
    type: Literal["track", "artist", "album", "playlist", "library"] | None = Field(
        default=None,
        description="track (default), artist, album, playlist (moods/genres like 'lo-fi', "
        "'workout'), or library for the user's Liked Songs",
    )
    shuffle: bool | None = None


async def media_play(args: PlayArgs, ctx: SkillContext) -> SkillResult:
    kind = args.type or "track"
    if kind == "library":
        await _spotify(f"set shuffling to {'true' if args.shuffle else 'false'}")
        await _spotify_play_uri("spotify:collection:tracks")
        return SkillResult("Playing your liked songs.")

    query = f"{args.query} {args.artist}" if args.artist else args.query
    if not SpotifySearch.configured():
        await macos.run("open", f"spotify:search:{urllib.parse.quote(query)}")
        return SkillResult(
            f"I opened Spotify's search for {query}. Set up Spotify search to let me play it.",
            ok=False,
            detail="Spotify Web API credentials missing (see README)",
        )

    item = await _search.find(query, kind)
    if item is None and kind != "track":
        item = await _search.find(query, "track")
    if item is None:
        return SkillResult(f"I couldn't find {query} on Spotify.", ok=False)

    if args.shuffle is not None:
        await _spotify(f"set shuffling to {'true' if args.shuffle else 'false'}")
    await _spotify_play_uri(str(item["uri"]))
    name = str(item.get("name", query))
    artists = item.get("artists") or []
    by = f" by {artists[0]['name']}" if item.get("type") in ("track", "album") and artists else ""
    return SkillResult(f"Playing {name}{by}.", detail=str(item["uri"]))


async def media_pause(args: NoArgs, ctx: SkillContext) -> SkillResult:
    await _spotify("pause")
    return SkillResult("Paused.")


async def media_resume(args: NoArgs, ctx: SkillContext) -> SkillResult:
    await _spotify("play")
    return SkillResult("Resuming.")


async def media_next(args: NoArgs, ctx: SkillContext) -> SkillResult:
    await _spotify("next track")
    return SkillResult("Next.")


async def media_previous(args: NoArgs, ctx: SkillContext) -> SkillResult:
    await _spotify("previous track")
    return SkillResult("Going back.")


# ----------------------------------------------------------------------------- YouTube


class YouTubeArgs(SkillArgs):
    query: str = Field(description="What to look for on YouTube")


def _youtube_top_result(query: str) -> tuple[str, str] | None:
    from yt_dlp import YoutubeDL  # type: ignore[import-untyped]

    opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True}
    with YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"ytsearch1:{query}", download=False)
    entries = (info or {}).get("entries") or []
    if not entries:
        return None
    return str(entries[0]["id"]), str(entries[0].get("title") or query)


async def youtube_play(args: YouTubeArgs, ctx: SkillContext) -> SkillResult:
    top = await asyncio.to_thread(_youtube_top_result, args.query)
    if top is None:
        return SkillResult(f"I couldn't find {args.query} on YouTube.", ok=False)
    video_id, title = top
    await macos.open_url(f"https://www.youtube.com/watch?v={video_id}")
    return SkillResult(f"Playing {title} on YouTube.")


async def youtube_search(args: YouTubeArgs, ctx: SkillContext) -> SkillResult:
    q = urllib.parse.quote_plus(args.query)
    await macos.open_url(f"https://www.youtube.com/results?search_query={q}")
    return SkillResult(f"Here are YouTube results for {args.query}.")


SKILLS = [
    Skill(Intent.PLAY, "Play music on Spotify: a song, artist, album, playlist, a mood or "
          "genre, or the user's Liked Songs. Call for any 'play ...' request that is not about "
          "YouTube.", PlayArgs, media_play),
    Skill(Intent.PAUSE, "Pause Spotify playback ('pause', 'stop the music').", NoArgs, media_pause),
    Skill(Intent.RESUME, "Resume Spotify playback.", NoArgs, media_resume),
    Skill(Intent.NEXT, "Skip to the next track on Spotify.", NoArgs, media_next),
    Skill(Intent.PREVIOUS, "Go back to the previous track on Spotify.", NoArgs, media_previous),
    Skill(Intent.YOUTUBE_PLAY, "Find a video on YouTube and play the top result in Chrome. "
          "Call when the user wants to watch or play something on YouTube.",
          YouTubeArgs, youtube_play),
    Skill(Intent.YOUTUBE_SEARCH, "Open YouTube search results in Chrome without playing. Call "
          "for 'search YouTube for ...' or 'show me ... videos'.", YouTubeArgs, youtube_search),
]  # fmt: skip
