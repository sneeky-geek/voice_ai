"""Where notes, lists and take-notes points are kept: one small SQLite file on this Mac.

Saving takes well under a millisecond, so Tommy can do it before answering. Nothing is
really deleted: removed entries are only hidden, so a misheard "delete that" can be undone.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PATH = Path.home() / "Library" / "Application Support" / "Tommy" / "notes.db"


@dataclass(frozen=True)
class Note:
    id: int
    text: str
    list: str  # "" for an ordinary note


class NoteStore:
    """``path`` None keeps notes in memory only: the safe default for tests and evals."""

    def __init__(self, path: Path | None = None) -> None:
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path or ":memory:", isolation_level=None)
        if path is not None:
            path.chmod(0o600)  # only this user can read it
            self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, text TEXT NOT NULL,"
            " list TEXT NOT NULL DEFAULT '', created REAL NOT NULL, removed REAL)"
        )

    def add(self, text: str, list_name: str = "") -> None:
        self._db.execute(
            "INSERT INTO notes (text, list, created) VALUES (?, ?, ?)",
            (text, list_name, time.time()),
        )

    def all(self, list_name: str = "") -> list[Note]:
        """Newest first for notes; lists keep the order things were added."""
        order = "id" if list_name else "id DESC"
        return self._rows(f"list = ? AND removed IS NULL ORDER BY {order}", list_name)

    def search(self, words: str, list_name: str | None = None) -> list[Note]:
        """Entries containing every word, newest first. None looks in notes and lists."""
        where, args = ["removed IS NULL"], []
        for word in words.split():
            escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where.append("text LIKE ? ESCAPE '\\'")
            args.append(f"%{escaped}%")
        if list_name is not None:
            where.append("list = ?")
            args.append(list_name)
        return self._rows(" AND ".join(where) + " ORDER BY id DESC", *args)

    def latest(self) -> Note | None:
        rows = self._rows("removed IS NULL ORDER BY id DESC LIMIT 1")
        return rows[0] if rows else None

    def remove(self, note: Note) -> None:
        self._db.execute("UPDATE notes SET removed = ? WHERE id = ?", (time.time(), note.id))

    def _rows(self, where: str, *args: str) -> list[Note]:
        rows = self._db.execute(f"SELECT id, text, list FROM notes WHERE {where}", args)
        return [Note(*row) for row in rows]
