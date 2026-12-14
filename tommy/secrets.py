"""Read and store secrets in the macOS Keychain (never in files in the repo).

Store one by hand (the value is prompted for, so it stays out of shell history):
    security add-generic-password -U -s tommy -a spotify_client_id -w

Read order: environment variable TOMMY_<NAME> (handy for dev), then Keychain item
service "tommy", account "<name>".
"""

from __future__ import annotations

import functools
import os

import keyring
from keyring.errors import KeyringError

SERVICE = "tommy"


@functools.cache
def get_secret(name: str) -> str | None:
    env = os.environ.get(f"TOMMY_{name.upper()}")
    if env:
        return env
    try:
        return keyring.get_password(SERVICE, name) or None
    except KeyringError:
        return None


def set_secret(name: str, value: str) -> None:
    """Save to the Keychain through the Security framework (not a command line, which
    other processes could read)."""
    keyring.set_password(SERVICE, name, value)
    get_secret.cache_clear()
