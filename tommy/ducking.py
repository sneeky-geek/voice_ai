"""Turn Spotify down while the user talks to Tommy, and back up when the turn is over.

Music in the room was the biggest cause of misheard turns: the microphone hears the song
as well as the user. Only Spotify's own volume changes, never the Mac's, so Tommy's voice
stays at full volume. Each change takes about 0.1 s and runs in the background, so
listening starts at once.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

log = logging.getLogger(__name__)

# Returns Spotify's volume before lowering it, or "" when nothing is playing.
_DUCK = """
on run argv
  if application "Spotify" is running then
    tell application "Spotify"
      if player state is playing then
        set oldVolume to sound volume
        set sound volume to (oldVolume * (item 1 of argv) / 100) as integer
        return oldVolume
      end if
    end tell
  end if
  return ""
end run
"""
_RESTORE = """
on run argv
  if application "Spotify" is running then
    tell application "Spotify" to set sound volume to (item 1 of argv) as integer
  end if
end run
"""

Runner = Callable[..., Awaitable[str]]


async def _osascript(script: str, *args: str) -> str:
    from tommy.skills import macos

    return await macos.run("osascript", "-e", script, *args, timeout=3.0)


class MusicDucker:
    """``duck()`` when Tommy starts listening, ``restore()`` when the turn ends.

    Safe to call twice: a second ``duck()`` doesn't take the lowered volume as the real one.
    Changes run one after another, so a quick restore can't overtake the duck before it.
    """

    def __init__(self, to_percent: int = 25, run: Runner = _osascript) -> None:
        self._to = to_percent
        self._run = run
        self._saved: int | None = None  # Spotify's volume before ducking
        self._wanted = False
        self._lock = asyncio.Lock()
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def ducked(self) -> bool:
        return self._saved is not None

    def duck(self) -> None:
        self._wanted = True
        self._spawn(self._apply())

    def restore(self) -> None:
        self._wanted = False
        self._spawn(self._apply())

    async def settle(self) -> None:
        """Wait for pending changes (tests, and shutdown)."""
        while self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    def _spawn(self, coro: Awaitable[None]) -> None:
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _apply(self) -> None:
        async with self._lock:
            try:
                if self._wanted and self._saved is None:
                    before = await self._run(_DUCK, str(self._to))
                    self._saved = int(before) if before.strip().isdigit() else None
                elif not self._wanted and self._saved is not None:
                    saved, self._saved = self._saved, None
                    await self._run(_RESTORE, str(saved))
            except Exception:  # music volume must never break a turn
                log.exception("couldn't change Spotify's volume")
