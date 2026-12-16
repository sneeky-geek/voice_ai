"""Numbers and lengths of time as people say them."""

from __future__ import annotations

import re

_UNITS = {
    "zero": 0, "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19,
}  # fmt: skip
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
         "eighty": 80, "ninety": 90}  # fmt: skip


def parse_number(words: str) -> float | None:
    """'25', 'twenty five', 'twenty-five', 'a', 'half an', '1.5' -> number."""
    w = words.strip().replace("-", " ")
    if re.fullmatch(r"\d+(?:\.\d+)?", w):
        return float(w)
    if w in ("half a", "half an", "half"):
        return 0.5
    total = 0
    parts = w.split()
    if not parts:
        return None
    for part in parts:
        if part in _TENS:
            total += _TENS[part]
        elif part in _UNITS:
            total += _UNITS[part]
        elif part == "hundred":
            total = max(total, 1) * 100
        else:
            return None
    return float(total)


_DURATION = re.compile(
    r"(?P<n>[\w.\- ]+?) ?(?P<unit>seconds?|secs?|minutes?|mins?|hours?|hrs?)"
    r"(?: and (?:a )?(?P<half>half))?"
)
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600}


def parse_duration(text: str) -> int | None:
    """'10 minutes', 'one hour', 'an hour and a half', '1 hour 30 minutes' -> seconds."""
    total = 0.0
    found = False
    for m in _DURATION.finditer(text):
        n = parse_number(m.group("n").removeprefix("and ").strip())
        if n is None:
            return None
        if m.group("half"):
            n += 0.5
        total += n * _UNIT_SECONDS[m.group("unit")[0]]
        found = True
    return int(total) if found and total > 0 else None
