"""Spotify and YouTube skills.

Spotify (ADR 0002, ADR 0010): starting something ("blinding lights by the weeknd",
"my liked songs", "some jazz") goes through the Spotify Web API signed in as the user
(tommy/skills/spotify.py): search for it, then start it on this Mac's Spotify app.
Pause / resume / next / previous use the desktop app's AppleScript (local, instant).
Not signed in: Tommy opens Spotify's search page and says how to connect.

YouTube: yt-dlp looks up the top search result (no API key), then Chrome opens it.
"""

from __future__ import annotations

import asyncio
import logging
import random
import urllib.parse
from typing import Any, Literal

from pydantic import Field

from tommy.fillers import HESITATION
from tommy.intents import Intent
from tommy.skills import macos
from tommy.skills.base import NoArgs, Skill, SkillArgs, SkillContext, SkillResult
from tommy.skills.spotify import SpotifyAPI, SpotifyError

log = logging.getLogger(__name__)

SPOTIFY = "Spotify"

# ----------------------------------------------------------------------------- Spotify


async def _spotify(command: str) -> str:
    return await macos.osascript(f'tell application "{SPOTIFY}" to {command}')


_spotify_api = SpotifyAPI()


class PlayArgs(SkillArgs):
    query: str = Field(description="What to play: song, artist, album or playlist name/mood")
    artist: str | None = Field(default=None, description="Artist, if the user named one")
    type: Literal["track", "artist", "album", "playlist", "library"] | None = Field(
        default=None,
        description="track (default), artist, album, playlist (moods/genres like 'lo-fi', "
        "'workout'), or library for the user's Liked Songs",
    )
    shuffle: bool | None = None


async def _device() -> str | None:
    """This Mac's Spotify player; launches the app and waits for it if needed."""
    device = await asyncio.to_thread(_spotify_api.computer_device)
    if device is None:
        await macos.open_app(SPOTIFY)
        for _ in range(20):  # the app registers with Spotify's servers within a few seconds
            await asyncio.sleep(0.5)
            device = await asyncio.to_thread(_spotify_api.computer_device)
            if device:
                break
    return device


async def _find(args: PlayArgs, kind: str) -> dict[str, Any] | None:
    query = " ".join(HESITATION.sub(" ", args.query).split())  # a model may keep the "uh"
    args = args.model_copy(update={"query": query or args.query})
    if args.artist:  # "Blinding Lights by The Weeknd" + artist "The Weeknd" -> "Blinding Lights"
        suffix = f" by {args.artist}".lower()
        if args.query.lower().endswith(suffix):
            args = args.model_copy(update={"query": args.query[: -len(suffix)]})
    if args.artist and kind == "track":
        hit = await asyncio.to_thread(
            _spotify_api.search, f"track:{args.query} artist:{args.artist}", "track"
        )
        if hit:
            return hit
    query = f"{args.query} {args.artist}" if args.artist else args.query
    hit = await asyncio.to_thread(_spotify_api.search, query, kind)
    if hit is None and kind != "track":
        hit = await asyncio.to_thread(_spotify_api.search, query, "track")
    return hit


async def _play_liked(device: str, shuffle: bool | None) -> None:
    try:
        uid = await asyncio.to_thread(_spotify_api.user_id)
        liked = f"spotify:user:{uid}:collection"
        await asyncio.to_thread(_spotify_api.play, device, context_uri=liked, shuffle=shuffle)
    except SpotifyError as e:
        if e.status in (401, 403, 404) or e.reason == "NO_ACTIVE_DEVICE":
            raise  # not signed in, no Premium or no player: the fallback would fail too
        # Liked Songs not accepted as a context: queue the latest 50 liked songs instead.
        uris = await asyncio.to_thread(_spotify_api.liked_track_uris)
        if shuffle:
            random.shuffle(uris)
        await asyncio.to_thread(_spotify_api.play, device, uris=uris, shuffle=shuffle)


def _spotify_error_speech(e: SpotifyError) -> str:
    if e.reason == "PREMIUM_REQUIRED":
        return "Spotify says playback control needs Premium on the signed-in account."
    if e.status == 401:
        return "I'm not signed in to Spotify any more. Run tommy dash dash spotify login."
    if e.reason == "NO_ACTIVE_DEVICE" or e.status == 404:
        return "Spotify isn't ready on this Mac. Open Spotify and try again."
    return "Spotify didn't accept that. Try again in a moment."


async def media_play(args: PlayArgs, ctx: SkillContext) -> SkillResult:
    kind = args.type or "track"
    if not SpotifyAPI.configured():
        query = f"{args.query} {args.artist}" if args.artist else args.query
        target = "collection:tracks" if kind == "library" else f"search:{urllib.parse.quote(query)}"
        await macos.run("open", f"spotify:{target}")
        return SkillResult(
            "I opened Spotify, but I can't press play until you connect me to your account.",
            ok=False,
            detail="Spotify not connected: run `uv run tommy --spotify-login` (see README)",
        )
    try:
        device = await _device()
        if device is None:
            return SkillResult("Spotify isn't ready on this Mac. Open Spotify and try again.",
                               ok=False)  # fmt: skip
        if kind == "library":
            await _play_liked(device, args.shuffle)
            return SkillResult("Playing your liked songs.")

        item = await _find(args, kind)
        if item is None:
            return SkillResult(f"I couldn't find {args.query} on Spotify.", ok=False)
        uri = str(item["uri"])
        if item.get("type") == "track":
            await asyncio.to_thread(_spotify_api.play, device, uris=[uri], shuffle=args.shuffle)
        else:  # album, playlist or artist: play it as a context so it keeps going
            await asyncio.to_thread(
                _spotify_api.play, device, context_uri=uri, shuffle=args.shuffle
            )
    except SpotifyError as e:
        log.warning("Spotify error: %s (%s)", e, e.reason)
        return SkillResult(_spotify_error_speech(e), ok=False, detail=str(e))

    name = str(item.get("name", args.query))
    artists = item.get("artists") or []
    by = f" by {artists[0]['name']}" if item.get("type") in ("track", "album") and artists else ""
    return SkillResult(f"Playing {name}{by}.", detail=uri)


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
