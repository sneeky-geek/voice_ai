"""Does a transcript stop mid-sentence? A word-level check on top of Smart Turn.

Smart Turn judges from the sound. Sometimes a voice sounds finished but the words
aren't ("Play the song from."), so after transcribing, Tommy also looks at the last
word. If it's one that can't end a request (a preposition, an article, "and", a
filler like "um", or a bare command verb), Tommy waits a little longer for the rest,
the way a person would.

Particles that often end real commands ("turn it on", "turn it up") are deliberately
not in the list.
"""

from __future__ import annotations

import re

UNFINISHED_LAST_WORDS = frozenset({
    # conjunctions
    "and", "or", "but", "because", "if", "then",
    # articles, possessives, quantifiers
    "the", "a", "an", "my", "your", "his", "her", "their", "our", "some", "any",
    # prepositions that need an object
    "to", "from", "for", "with", "of", "by", "at", "about", "into", "than", "via",
    # fillers
    "um", "uh", "er", "erm", "hmm", "mm", "like",
    # command verbs that need an object
    "play", "open", "launch", "set", "search", "find", "put", "show", "start", "call",
    "book", "watch", "close", "quit",
})  # fmt: skip


def sounds_unfinished(text: str) -> bool:
    words = re.findall(r"[a-z']+", text.lower())
    return bool(words) and words[-1] in UNFINISHED_LAST_WORDS
