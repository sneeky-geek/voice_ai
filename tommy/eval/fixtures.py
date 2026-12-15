"""Fixed stand-ins so evals and tests give the same answer on every machine (and in CI)."""

from __future__ import annotations

# "Installed" apps: which names count as apps decides how "open X" is routed.
FAKE_APPS = {
    name.lower(): name
    for name in ["Google Chrome", "Spotify", "Safari", "Visual Studio Code", "Finder",
                 "System Settings", "Notes", "Mail", "Calendar", "Terminal"]
}  # fmt: skip


def use_fixed_apps() -> None:
    """Make app lookups use FAKE_APPS instead of scanning /Applications."""
    from tommy.skills import macos

    macos.installed_apps = lambda: FAKE_APPS  # type: ignore[assignment]
