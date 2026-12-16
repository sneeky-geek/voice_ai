"""Well-known websites by their spoken name, so "open YouTube" never needs the LLM."""

from __future__ import annotations

SITES = {
    "youtube": "youtube.com",
    "gmail": "mail.google.com",
    "google": "google.com",
    "google maps": "maps.google.com",
    "maps": "maps.google.com",
    "google drive": "drive.google.com",
    "google docs": "docs.google.com",
    "google calendar": "calendar.google.com",
    "github": "github.com",
    "linkedin": "linkedin.com",
    "instagram": "instagram.com",
    "facebook": "facebook.com",
    "twitter": "x.com",
    "reddit": "reddit.com",
    "whatsapp": "web.whatsapp.com",
    "netflix": "netflix.com",
    "amazon": "amazon.com",
    "flipkart": "flipkart.com",
    "wikipedia": "wikipedia.org",
    "chatgpt": "chatgpt.com",
    "claude": "claude.ai",
}


def resolve_site(spoken: str) -> str | None:
    """'my LinkedIn', 'the YouTube website' -> its address."""
    name = spoken.lower().strip()
    for prefix in ("the ", "my "):
        name = name.removeprefix(prefix)
    for suffix in (" app", " website", " site", " page"):
        name = name.removesuffix(suffix)
    return SITES.get(name.strip())
