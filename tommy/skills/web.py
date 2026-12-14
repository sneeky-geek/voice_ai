"""Web skills (open a search or a site in Chrome) and conversation-control skills."""

from __future__ import annotations

import urllib.parse

from pydantic import Field

from tommy.intents import Intent
from tommy.skills import macos
from tommy.skills.base import NoArgs, Skill, SkillArgs, SkillContext, SkillResult


class SearchArgs(SkillArgs):
    query: str


class UrlArgs(SkillArgs):
    url: str = Field(description="Website address, e.g. 'github.com' or 'https://mail.google.com'")


async def web_search(args: SearchArgs, ctx: SkillContext) -> SkillResult:
    q = urllib.parse.quote_plus(args.query)
    await macos.open_url(f"https://www.google.com/search?q={q}")
    return SkillResult(f"Searching for {args.query}.")


async def open_url(args: UrlArgs, ctx: SkillContext) -> SkillResult:
    await macos.open_url(args.url)
    site = args.url.split("://")[-1].split("/")[0].removeprefix("www.")
    return SkillResult(f"Opening {site}.")


# Conversation control: handled on the fast path, never sent to Claude as tools.

HELP_TEXT = (
    "I can open and close apps, change the volume, set timers, play music on Spotify, "
    "play or search YouTube, search the web, and answer questions."
)


async def confirm(args: NoArgs, ctx: SkillContext) -> SkillResult:
    return SkillResult("There's nothing waiting for confirmation.")


async def cancel(args: NoArgs, ctx: SkillContext) -> SkillResult:
    return SkillResult("Okay.")


async def help_(args: NoArgs, ctx: SkillContext) -> SkillResult:
    return SkillResult(HELP_TEXT)


async def thanks(args: NoArgs, ctx: SkillContext) -> SkillResult:
    return SkillResult("Anytime.")


SKILLS = [
    Skill(Intent.WEB_SEARCH, "Open a Google search in Chrome. Call when the user asks to "
          "search, google or look something up and wants to see results, not a spoken answer.",
          SearchArgs, web_search),
    Skill(Intent.OPEN_URL, "Open a website in Chrome, e.g. 'open github', 'go to gmail'. Use "
          "the site's real address.", UrlArgs, open_url),
    Skill(Intent.CONFIRM, "", NoArgs, confirm, expose_to_llm=False),
    Skill(Intent.CANCEL, "", NoArgs, cancel, expose_to_llm=False),
    Skill(Intent.HELP, "", NoArgs, help_, expose_to_llm=False),
    Skill(Intent.SMALLTALK, "", NoArgs, thanks, expose_to_llm=False),
]  # fmt: skip
