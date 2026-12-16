"""Small async helpers for controlling macOS: run commands, AppleScript, apps, URLs."""

from __future__ import annotations

import asyncio
import difflib
import functools
from pathlib import Path

BROWSER = "Google Chrome"

_APP_DIRS = [
    Path("/Applications"),
    Path("/System/Applications"),
    Path("/System/Applications/Utilities"),
    Path("/System/Library/CoreServices"),  # Finder
    Path.home() / "Applications",
]

# Spoken names (and common mishearings) -> app names.
APP_ALIASES = {
    "chrome": "Google Chrome",
    "google chrome": "Google Chrome",
    "vs code": "Visual Studio Code",
    "vscode": "Visual Studio Code",
    "versus code": "Visual Studio Code",
    "visual studio": "Visual Studio Code",
    "code": "Visual Studio Code",
    "settings": "System Settings",
    "system preferences": "System Settings",
    "terminal": "Terminal",
    "files": "Finder",
}


class CommandError(RuntimeError):
    pass


async def run(*cmd: str, timeout: float = 10.0) -> str:
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except (TimeoutError, asyncio.CancelledError):
        proc.kill()  # or it could still act later, after we've given up on it
        raise
    if proc.returncode != 0:
        raise CommandError(f"{cmd[0]} failed: {err.decode().strip()}")
    return out.decode().strip()


async def osascript(script: str, timeout: float = 10.0) -> str:
    return await run("osascript", "-e", script, timeout=timeout)


def applescript_string(value: str) -> str:
    """Quote a value for use inside an AppleScript string literal."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


@functools.cache
def installed_apps() -> dict[str, str]:
    """Lower-case name -> real name for every .app in the standard folders."""
    apps: dict[str, str] = {}
    for folder in _APP_DIRS:
        if folder.is_dir():
            for app in folder.glob("*.app"):
                apps[app.stem.lower()] = app.stem
    return apps


def resolve_app(spoken: str, apps: dict[str, str] | None = None) -> str | None:
    """Map a spoken app name to an installed app, or None if nothing matches well."""
    apps = installed_apps() if apps is None else apps
    name = spoken.lower().strip()
    name = name.removeprefix("the ").removesuffix(" app").strip()
    if name in APP_ALIASES:
        alias = APP_ALIASES[name]
        return alias if alias.lower() in apps else None
    if name in apps:
        return apps[name]
    # Strict cutoff: "gmail" must not become "Mail".
    close = difflib.get_close_matches(name, list(apps), n=1, cutoff=0.9)
    return apps[close[0]] if close else None


async def open_app(name: str) -> None:
    await run("open", "-a", name)


async def quit_app(name: str) -> None:
    await osascript(f"tell application {applescript_string(name)} to quit")


async def open_url(url: str, browser: str = BROWSER) -> None:
    if "://" not in url:
        url = "https://" + url
    await run("open", "-a", browser, url)
