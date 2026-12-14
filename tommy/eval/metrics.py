"""Evaluation metrics: word error rate and latency percentiles."""

from __future__ import annotations

import re
from collections.abc import Sequence

import numpy as np

_NUMBER_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "fifteen": "15", "twenty": "20", "thirty": "30", "fifty": "50", "hundred": "100",
}  # fmt: skip


def normalize(text: str) -> list[str]:
    """Lowercase, unify '%'/'percent' and number words, drop punctuation; return words."""
    text = text.lower().replace("%", " percent").replace("per cent", "percent").replace("-", " ")
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)  # 5,000 -> 5000
    text = re.sub(r"[^\w\s']", " ", text)
    return [_NUMBER_WORDS.get(w, w) for w in text.split()]


def word_errors(reference: str, hypothesis: str) -> tuple[int, int]:
    """(edit distance in words, number of reference words)."""
    ref, hyp = normalize(reference), normalize(hypothesis)
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h))
        prev = cur
    return prev[-1], len(ref)


def wer(pairs: Sequence[tuple[str, str]]) -> float:
    """Corpus word error rate over (reference, hypothesis) pairs."""
    errors = total = 0
    for ref, hyp in pairs:
        e, n = word_errors(ref, hyp)
        errors += e
        total += n
    return errors / total if total else 0.0


def percentile(values: Sequence[float], p: float) -> float:
    return float(np.percentile(values, p)) if values else float("nan")
