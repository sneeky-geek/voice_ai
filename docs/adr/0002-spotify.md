# ADR 0002: Spotify as the music service

- **Status:** Accepted
- **Date:** 2026-12-15

## Context
Tommy has to play specific songs, artists, albums and playlists by voice, and control
playback (pause, skip, volume).

## Decision
Use Spotify.
- **Playback control** (play, pause, next, previous, play a given track URI): AppleScript
  to the Spotify desktop app. Works on free and Premium accounts, no network round trip.
- **Search** ("play blinding lights by the weeknd" → track URI): Spotify Web API.

## Alternatives considered
- **Apple Music:** good AppleScript support, but not the user's service.
- **Spotify Web API for playback too:** works across devices, but playback control
  requires Premium and adds network latency.

## Consequences
- The Spotify desktop app must be installed (Tommy can launch it).
- Needs a Spotify developer app (client ID) for search; token stored in Keychain.
