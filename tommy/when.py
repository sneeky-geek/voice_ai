"""Turns spoken times ("tomorrow at 5", "friday morning") into a date and time.

Done in code because small language models are bad at dates: the model only passes on the
words. Returns None when the words aren't understood, so Tommy asks instead of guessing.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Literal

from tommy.spoken_numbers import parse_duration, parse_number

_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
           "september", "october", "november", "december"]  # fmt: skip
_PARTS = {"morning": 9, "afternoon": 15, "evening": 18, "tonight": 20, "night": 20}

_DAY = re.compile(rf"\b(next |this )?({'|'.join(_DAYS)})\b")
_MONTH = "|".join(_MONTHS)
_DATE = re.compile(rf"\b(?:(\d{{1,2}}) (?:of )?({_MONTH})|({_MONTH}) (\d{{1,2}}))\b")
_CLOCK = re.compile(r"\b(\d{1,2})(?::(\d{2}))? ?(am|pm)?\b(?! (?:of|days?|weeks?)\b)")


def parse_when(text: str, now: dt.datetime) -> dt.datetime | None:
    t = _tidy(text)
    if t.startswith("in "):
        return _from_now(t[3:], now)

    day, t = _take_day(t, now.date())
    part = next((p for p in _PARTS if re.search(rf"\b{p}\b", t)), None)
    clock = _take_clock(t.strip())
    if clock is False:
        return None
    if clock is None:
        if part is None and day is None:
            return None
        at = dt.time(_PARTS[part] if part else 9)
        when = dt.datetime.combine(day or now.date(), at)
        return when if when > now else None

    hour, minute, half = clock
    if hour > 12 or hour == 0 or half:
        hours = [hour % 12 + (12 if half == "pm" else 0) if half else hour]
    elif part == "morning":
        hours = [hour % 12]
    elif part:
        hours = [hour % 12 + 12]
    elif day is None or day == now.date():
        hours = [hour % 12, hour % 12 + 12]  # whichever comes next
    else:  # "tomorrow at 5" is the afternoon, "tomorrow at 9" the morning
        hours = [hour if 8 <= hour <= 11 else hour % 12 + 12]
    first = day or now.date()
    for h in hours:
        when = dt.datetime.combine(first, dt.time(h, minute))
        if when > now:
            return when
    if day is None:  # already past today, so tomorrow
        return dt.datetime.combine(first + dt.timedelta(days=1), dt.time(hours[0], minute))
    return None


def say_when(when: dt.datetime, now: dt.datetime) -> str:
    """'tomorrow at 5 PM': said back, so the user can catch a mistake."""
    minutes = f":{when.minute:02d}" if when.minute else ""
    clock = f"{when.hour % 12 or 12}{minutes} {'PM' if when.hour >= 12 else 'AM'}"
    days = (when.date() - now.date()).days
    if days == 0:
        day = "today"
    elif days == 1:
        day = "tomorrow"
    elif days < 7:
        day = f"on {_DAYS[when.weekday()].capitalize()}"
    else:
        day = f"on {when:%A}, {when.day} {when:%B}"
    return f"{day} at {clock}"


def _tidy(text: str) -> str:
    t = text.lower().strip()
    t = re.sub(r"\b([ap])\.? ?m\b\.?", r"\1m", t)
    t = re.sub(r"[,!?]|\.(?!\d)", " ", t).replace("-", " ")
    t = re.sub(r"(\d{1,2})\.(\d{2})\b", r"\1:\2", t)  # "5.30"
    ordinal = r"(\d{1,2})(?:st|nd|rd|th)\b"
    t = re.sub(rf"{ordinal}(?= (?:of )?(?:{_MONTH}))", r"\1", t)
    t = re.sub(rf"(?<=[a-z]) {ordinal}", r" \1", t) if re.search(rf"(?:{_MONTH}) \d", t) else t
    t = re.sub(rf"(?:\bthe )?{ordinal}", r"@\1", t)  # "the 20th" of some month, not 8 PM
    t = re.sub(r"\bnoon\b|\bmidday\b", "12 pm", t)
    t = re.sub(r"\bmidnight\b", "11:59 pm", t)
    t = re.sub(r"\bo'? ?clock\b", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    if t.startswith("in "):
        return t
    return _digits(t)


def _digits(t: str) -> str:
    """'half past five' -> '5:30', 'five thirty' -> '5:30', 'five' -> '5'."""
    words = [str(int(n)) if w not in ("a", "an") and (n := parse_number(w)) is not None
             and n == int(n) else w for w in t.split()]  # fmt: skip
    t = " ".join(words)
    t = re.sub(r"\bhalf past (\d{1,2})\b", r"\1:30", t)
    t = re.sub(r"\b(?:a )?quarter past (\d{1,2})\b", r"\1:15", t)
    t = re.sub(r"\b(?:a )?quarter to (\d{1,2})\b", lambda m: f"{(int(m[1]) - 2) % 12 + 1}:45", t)
    t = re.sub(r"\b(20|30|40|50) ([1-9])\b", lambda m: str(int(m[1]) + int(m[2])), t)
    return re.sub(r"\b(1[0-2]|[1-9]) ([1-5]\d)\b", r"\1:\2", t)


def _from_now(t: str, now: dt.datetime) -> dt.datetime | None:
    if m := re.fullmatch(r"(.+?) (day|week)s?", t):
        n = parse_number(m[1])
        days = n * (7 if m[2] == "week" else 1) if n else None
        return now + dt.timedelta(days=days) if days and days <= 3650 else None
    seconds = parse_duration(t)
    return now + dt.timedelta(seconds=seconds) if seconds else None


def _take_day(t: str, today: dt.date) -> tuple[dt.date | None, str]:
    """The day, and the words left over."""
    for words, ahead in (("day after tomorrow", 2), ("tomorrow", 1), ("today", 0), ("tonight", 0)):
        if re.search(rf"\b{words}\b", t):
            return today + dt.timedelta(days=ahead), t if words == "tonight" else t.replace(
                words, " "
            )
    if m := _DAY.search(t):
        ahead = (_DAYS.index(m[2]) - today.weekday()) % 7 or 7
        return today + dt.timedelta(days=ahead), t.replace(m[0], " ")
    if m := re.search(r"@(\d{1,2})", t):
        for month in range(today.month, today.month + 12):
            try:
                day = dt.date(today.year + (month - 1) // 12, (month - 1) % 12 + 1, int(m[1]))
            except ValueError:  # no 31st in this month
                continue
            if day > today:
                return day, t.replace(m[0], " ")
        return None, t
    if m := _DATE.search(t):
        name, number = (m[2], m[1]) if m[1] else (m[3], m[4])
        try:
            day = dt.date(today.year, _MONTHS.index(name) + 1, int(number))
            if day < today:
                day = day.replace(year=today.year + 1)
        except ValueError:
            return None, t
        return day, t.replace(m[0], " ")
    if re.search(r"\bnext week\b", t):
        return today + dt.timedelta(days=7), t.replace("next week", " ")
    return None, t


def _take_clock(t: str) -> tuple[int, int, str | None] | Literal[False] | None:
    """(hour, minute, am/pm); None if no time was said; False if it can't be a time."""
    for m in _CLOCK.finditer(t):
        # A bare number is only a time after "at" or on its own: not in "the purple one".
        if not (m[2] or m[3] or re.search(r"(?:^|\b(?:at|by|around|about) )$", t[: m.start()])):
            continue
        hour, minute = int(m[1]), int(m[2] or 0)
        if hour > 23 or minute > 59 or (m[3] and not 1 <= hour <= 12):
            return False
        return hour, minute, m[3]
    return None
