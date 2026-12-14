"""Splits streamed text into speakable chunks so speech starts before the text is complete.

The first chunk may end at a clause boundary (comma, colon, semicolon) so the first
audio is short and arrives fast; later chunks end at sentence boundaries, which sound
more natural.
"""

from __future__ import annotations

import re

# A sentence ends at . ! ? (optionally followed by quotes/brackets) and then whitespace.
# Requires the whitespace so "3.5" and "e.g." mid-stream don't split early.
_SENTENCE = re.compile(r"(?<=[.!?])[\"')\]]*\s+")
# A clause ends at , : ; followed by whitespace ("1,000" is not split).
_CLAUSE = re.compile(r"(?<=[,:;])\s+")


class SentenceBuffer:
    def __init__(self, *, min_chars: int = 2, first_clause_min_words: int = 2) -> None:
        self._buf = ""
        self._min_chars = min_chars
        self._first_clause_min_words = first_clause_min_words
        self._emitted_any = False

    def push(self, chunk: str) -> list[str]:
        """Add text; return any chunks that are now ready to speak."""
        self._buf += chunk
        out: list[str] = []
        while match := self._next_boundary():
            piece = self._buf[: match.end()].strip()
            self._buf = self._buf[match.end() :]
            if len(piece) >= self._min_chars:
                out.append(piece)
                self._emitted_any = True
        return out

    def _next_boundary(self) -> re.Match[str] | None:
        sentence = _SENTENCE.search(self._buf)
        if self._emitted_any:
            return sentence
        clause = _CLAUSE.search(self._buf)
        if clause and (sentence is None or clause.start() < sentence.start()):
            words = len(self._buf[: clause.start()].split())
            if words >= self._first_clause_min_words:
                return clause
        return sentence

    def flush(self) -> list[str]:
        """Return whatever is left once the text stream has ended."""
        rest, self._buf = self._buf.strip(), ""
        return [rest] if rest else []
