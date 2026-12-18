"""Spotify is turned down while the user talks, and back up afterwards."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path

import pytest

from tommy import ducking
from tommy.ducking import MusicDucker


@pytest.mark.skipif(not shutil.which("osacompile"), reason="macOS only")
@pytest.mark.parametrize("script", [ducking._DUCK, ducking._RESTORE])
def test_the_applescripts_compile(script: str, tmp_path: Path) -> None:
    """Compiled, never run: a test mustn't change the user's music. ("before" is an
    AppleScript keyword, and using it as a name broke ducking once.)"""
    done = subprocess.run(["osacompile", "-o", str(tmp_path / "s.scpt"), "-e", script],
                          capture_output=True, text=True)  # fmt: skip
    assert done.returncode == 0, done.stderr


class FakeSpotify:
    def __init__(self, playing: bool = True, volume: int = 80) -> None:
        self.playing = playing
        self.volume = volume
        self.calls = 0

    async def run(self, script: str, *args: str) -> str:
        self.calls += 1
        await asyncio.sleep(0.01)  # like osascript: takes a moment
        if "player state is playing" in script:
            if not self.playing:
                return ""
            before = self.volume
            self.volume = before * int(args[0]) // 100
            return str(before)
        self.volume = int(args[0])
        return ""


async def test_music_goes_down_while_listening_and_back_up_after() -> None:
    spotify = FakeSpotify()
    ducker = MusicDucker(25, run=spotify.run)
    ducker.duck()
    ducker.duck()  # barge-in starts listening again: must not save the lowered volume
    await ducker.settle()
    assert spotify.volume == 20 and ducker.ducked
    ducker.restore()
    await ducker.settle()
    assert spotify.volume == 80 and not ducker.ducked


async def test_a_quick_turn_still_ends_at_the_old_volume() -> None:
    spotify = FakeSpotify()
    ducker = MusicDucker(25, run=spotify.run)
    ducker.duck()
    ducker.restore()  # before the duck has even finished
    await ducker.settle()
    assert spotify.volume == 80


async def test_nothing_changes_when_no_music_is_playing() -> None:
    spotify = FakeSpotify(playing=False)
    ducker = MusicDucker(25, run=spotify.run)
    ducker.duck()
    await ducker.settle()
    spotify.volume = 55  # "play Blinding Lights" started music during the turn
    ducker.restore()
    await ducker.settle()
    assert spotify.volume == 55 and spotify.calls == 1


async def test_a_failing_script_never_breaks_a_turn() -> None:
    async def broken(script: str, *args: str) -> str:
        raise RuntimeError("osascript failed")

    ducker = MusicDucker(25, run=broken)
    ducker.duck()
    ducker.restore()
    await ducker.settle()
    assert not ducker.ducked
