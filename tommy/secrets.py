"""Read secrets from the environment or the macOS Keychain (never from files in the repo).

Store one with:
    security add-generic-password -U -s tommy -a spotify_client_id -w '<value>'

Read order: environment variable TOMMY_<NAME> (handy for dev), then Keychain item
service "tommy", account "<name>".
"""

from __future__ import annotations

import functools
import os
import subprocess


@functools.cache
def get_secret(name: str) -> str | None:
    env = os.environ.get(f"TOMMY_{name.upper()}")
    if env:
        return env
    try:
        out = subprocess.run(
            ["security", "find-generic-password", "-s", "tommy", "-a", name, "-w"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() or None if out.returncode == 0 else None
