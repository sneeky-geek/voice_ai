"""Shared fixtures."""

from __future__ import annotations

import pytest

from tommy.eval.fixtures import FAKE_APPS
from tommy.skills import macos


@pytest.fixture(autouse=True)
def fake_installed_apps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(macos, "installed_apps", lambda: FAKE_APPS)
