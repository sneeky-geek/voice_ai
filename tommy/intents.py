"""Catalog of intents Tommy understands, with their permission tier (PLAN.md section 3).

Phase 2 turns each intent into a skill with a typed argument schema. For now the
catalog is what the eval set (evals/cases.yaml) is labelled against.
"""

from __future__ import annotations

from enum import IntEnum, StrEnum


class Tier(IntEnum):
    SAFE = 0  # runs immediately
    CHANGES_STATE = 1  # runs, then says what it did
    IRREVERSIBLE = 2  # reads back details and waits for "confirm"


class Intent(StrEnum):
    # System
    OPEN_APP = "system.open_app"
    QUIT_APP = "system.quit_app"
    VOLUME_SET = "system.volume_set"
    VOLUME_CHANGE = "system.volume_change"
    MUTE = "system.mute"
    TIMER_SET = "timer.set"  # also changes the length of one just started
    TIMER_CANCEL = "timer.cancel"
    TIMER_SHOW = "timer.show"  # how long is left
    CLOCK = "system.clock"  # the time or date
    # Notes, lists and reminders
    NOTE_ADD = "note.add"
    NOTE_SHOW = "note.show"
    NOTE_REMOVE = "note.remove"
    NOTE_START = "note.start"  # every sentence is a point until "done"
    LIST_ADD = "list.add"
    REMINDER_ADD = "reminder.add"
    # Media (Spotify + YouTube)
    PLAY = "media.play"
    PAUSE = "media.pause"
    RESUME = "media.resume"
    NEXT = "media.next"
    PREVIOUS = "media.previous"
    YOUTUBE_PLAY = "media.youtube_play"
    YOUTUBE_SEARCH = "media.youtube_search"
    # Web
    WEB_SEARCH = "web.search"
    OPEN_URL = "web.open_url"
    # Travel
    SEARCH_FLIGHTS = "travel.search_flights"
    SEARCH_HOTELS = "travel.search_hotels"
    BOOK = "travel.book"
    # Conversation
    ANSWER = "assistant.answer"
    CONFIRM = "assistant.confirm"
    CANCEL = "assistant.cancel"
    CLARIFY = "assistant.clarify"
    HELP = "assistant.help"
    SMALLTALK = "assistant.smalltalk"
    UNSUPPORTED = "assistant.unsupported"  # asked for something Tommy has no skill for
    HISTORY = "assistant.history"  # what Tommy did earlier ("what was that song?")


TIERS: dict[Intent, Tier] = {
    Intent.QUIT_APP: Tier.CHANGES_STATE,
    Intent.TIMER_SET: Tier.CHANGES_STATE,
    Intent.TIMER_CANCEL: Tier.CHANGES_STATE,
    Intent.REMINDER_ADD: Tier.CHANGES_STATE,
    Intent.NOTE_REMOVE: Tier.CHANGES_STATE,
    Intent.BOOK: Tier.IRREVERSIBLE,
}


# Only reading or talking: not worth remembering as something Tommy did.
NOT_LOGGED = {
    Intent.CLOCK, Intent.NOTE_SHOW, Intent.TIMER_SHOW, Intent.HISTORY, Intent.ANSWER,
    Intent.CONFIRM, Intent.CANCEL, Intent.CLARIFY, Intent.HELP, Intent.SMALLTALK,
    Intent.UNSUPPORTED,
}  # fmt: skip


def tier_of(intent: Intent) -> Tier:
    return TIERS.get(intent, Tier.SAFE)
