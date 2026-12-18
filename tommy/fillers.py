"""Sounds people make while thinking ("uh", "um"). Never part of a name or a command."""

from __future__ import annotations

import re

HESITATION = re.compile(r"\b(?:u+h+|u+m+|uhm+|erm+|hmm+)\b", re.I)
