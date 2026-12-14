"""Shared fixtures."""

from __future__ import annotations

import pytest

from tommy.skills import macos

# A fixed set of "installed" apps so router tests don't depend on this machine.
FAKE_APPS = {
    name.lower(): name
    for name in ["Google Chrome", "Spotify", "Safari", "Visual Studio Code", "Finder",
                 "System Settings", "Notes", "Mail", "Calendar", "Terminal"]
}  # fmt: skip


@pytest.fixture(autouse=True)
def fake_installed_apps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(macos, "installed_apps", lambda: FAKE_APPS)
