"""Shared fixtures."""

from __future__ import annotations

import pytest

from tommy.eval.fixtures import FAKE_APPS
from tommy.skills import macos


@pytest.fixture(autouse=True)
def fake_installed_apps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(macos, "installed_apps", lambda: FAKE_APPS)


@pytest.fixture(autouse=True)
def mac_calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    """Tests never touch the real Mac. Returns the commands that would have run."""
    calls: list[tuple[str, ...]] = []

    async def run(*cmd: str, timeout: float = 10.0) -> str:
        calls.append(cmd)
        return ""

    monkeypatch.setattr(macos, "run", run)
    return calls
