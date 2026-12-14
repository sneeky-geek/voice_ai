# ADR 0010: Start Spotify playback through the Web API, signed in as the user

- **Status:** Accepted (refines ADR 0002)
- **Date:** 2026-12-15

## Context
In daily use Tommy opened Spotify and showed search results or Liked Songs, but never
started playback. Tested on the user's Mac:
- AppleScript `play track "spotify:track:<id>"` plays a song, but only given its ID.
  Without Web API credentials Tommy could only open the search page.
- Spotify ignores Liked Songs from AppleScript: `spotify:collection:tracks` and
  `spotify:user:<name>:collection` both leave the player stopped, including when
  passed as a playback context.

Since February 2026, Spotify Web API apps in development mode require the app owner
to have Premium. The user has Premium.

## Decision
- Sign in once with OAuth authorization code + PKCE (`uv run tommy --spotify-login`):
  no client secret; the refresh token is stored in the macOS Keychain via `keyring`;
  access tokens stay in memory and refresh automatically (Spotify rotates refresh
  tokens; the new one is saved).
- "Play X": Web API search (with `track:` / `artist:` filters when an artist is named),
  then `PUT /me/player/play` on this Mac's Spotify device: a song by URI, an album,
  playlist or artist as a context so it keeps playing.
- Liked Songs: play the `spotify:user:<id>:collection` context; if Spotify rejects it,
  queue the 50 most recent liked songs.
- If the Mac's Spotify app isn't running, open it and wait up to 10 s for it to appear
  as a device.
- Pause / resume / next / previous stay on AppleScript: local and instant.

## Alternatives considered
- **Clicking Play via macOS Accessibility (UI scripting):** works on free accounts, but
  breaks whenever Spotify redesigns its app and needs Accessibility permission.
  Kept as the option if the user ever drops Premium.
- **Client-credentials flow (app-only token):** finds songs but can't read Liked Songs
  or start playback, and needs a client secret.

## Consequences
- Requires Premium and a one-time developer app + sign-in (README, "Spotify").
- Each "play" makes 2–3 web requests (~200–400 ms) before music starts.
- Development-mode limits (5 users, capped search results) don't matter for one user.
