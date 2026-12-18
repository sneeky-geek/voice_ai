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
class Action:
    """Something Tommy did, kept so it can say later what it did and when."""

    at: float  # time.time()
    intent: str
    said: str  # what Tommy said about it, e.g. "Playing Blinding Lights by The Weeknd."
    heard: str  # what the user said


@dataclass(frozen=True)
class SavedTimer:
    id: int
    label: str
    seconds: int
    ends: float  # time.time() when it goes off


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
        # Shared by threads: speech-to-text reads list items for its hints on its own thread.
        # Python's SQLite is built "serialized" (threadsafety 3), so that is safe.
        self._db = sqlite3.connect(
            path or ":memory:", isolation_level=None, check_same_thread=False
        )
        if path is not None:
            path.chmod(0o600)  # only this user can read it
            self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, text TEXT NOT NULL,"
            " list TEXT NOT NULL DEFAULT '', created REAL NOT NULL, removed REAL)"
        )
        # What Tommy did: for "what was that song earlier?" and the "Earlier:" line.
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS actions (at REAL NOT NULL, intent TEXT NOT NULL,"
            " said TEXT NOT NULL, heard TEXT NOT NULL)"
        )
        self._db.execute("CREATE INDEX IF NOT EXISTS actions_at ON actions (at)")
        # Running timers, so they still go off after Tommy restarts. A row goes when it ends.
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS timers (id INTEGER PRIMARY KEY, label TEXT NOT NULL,"
            " seconds INTEGER NOT NULL, ends REAL NOT NULL)"
        )

    def add_action(self, intent: str, said: str, heard: str, at: float | None = None) -> None:
        self._db.execute(
            "INSERT INTO actions (at, intent, said, heard) VALUES (?, ?, ?, ?)",
            (time.time() if at is None else at, intent, said, heard),
        )

    def actions(self, since: float, before: float | None = None) -> list[Action]:
        """Oldest first."""
        rows = self._db.execute(
            "SELECT at, intent, said, heard FROM actions WHERE at >= ? AND at < ? ORDER BY at",
            (since, time.time() + 1 if before is None else before),
        )
        return [Action(*row) for row in rows]

    def lists(self) -> dict[str, list[str]]:
        """Every list that has something on it, with its items in the order added."""
        out: dict[str, list[str]] = {}
        rows = self._db.execute(
            "SELECT list, text FROM notes WHERE list != '' AND removed IS NULL ORDER BY id"
        )
        for name, text in rows:
            out.setdefault(name, []).append(text)
        return out

    def add_timer(self, label: str, seconds: int, ends: float) -> int:
        cur = self._db.execute(
            "INSERT INTO timers (label, seconds, ends) VALUES (?, ?, ?)", (label, seconds, ends)
        )
        return int(cur.lastrowid or 0)

    def end_timer(self, timer_id: int) -> None:
        self._db.execute("DELETE FROM timers WHERE id = ?", (timer_id,))

    def timers(self) -> list[SavedTimer]:
        rows = self._db.execute("SELECT id, label, seconds, ends FROM timers ORDER BY id")
        return [SavedTimer(*row) for row in rows]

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
