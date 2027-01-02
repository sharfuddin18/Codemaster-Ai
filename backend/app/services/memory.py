"""Conversation memory, saved in data/memory.db so it survives a restart.

Two kinds are kept: recent turns, which are per session, and facts the user
asked Codemaster to remember, which are always used.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from ..config import data_dir, settings

ANSWER_CHARS = 1000  # a long past answer is shortened when it is sent again


class Memory:
    def __init__(self, path: Path | None = None):
        self._path = path

    @contextmanager
    def _db(self):
        conn = sqlite3.connect(self._path or data_dir() / "memory.db", timeout=30)
        try:
            with conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS turns (id INTEGER PRIMARY KEY, session TEXT NOT NULL,"
                    " user TEXT NOT NULL, ai TEXT NOT NULL, at TEXT NOT NULL)"
                )
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS facts (id INTEGER PRIMARY KEY, text TEXT NOT NULL UNIQUE,"
                    " at TEXT NOT NULL)"
                )
                yield conn
        finally:
            conn.close()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def add_turn(self, session: str, user: str, ai: str) -> None:
        with self._db() as db:
            db.execute(
                "INSERT INTO turns (session, user, ai, at) VALUES (?, ?, ?, ?)", (session, user, ai, self._now())
            )

    def turns(self, session: str, limit: int = 20) -> list[dict]:
        """Return the latest turns, oldest first."""
        with self._db() as db:
            rows = db.execute(
                "SELECT user, ai, at FROM turns WHERE session = ? ORDER BY id DESC LIMIT ?", (session, limit)
            ).fetchall()
        return [{"user": user, "ai": ai, "at": at} for user, ai, at in reversed(rows)]

    def clear(self, session: str) -> int:
        with self._db() as db:
            return db.execute("DELETE FROM turns WHERE session = ?", (session,)).rowcount

    def remember(self, text: str) -> None:
        with self._db() as db:
            db.execute("INSERT OR IGNORE INTO facts (text, at) VALUES (?, ?)", (text.strip(), self._now()))

    def facts(self) -> list[dict]:
        with self._db() as db:
            return [{"id": key, "text": text} for key, text in db.execute("SELECT id, text FROM facts ORDER BY id")]

    def forget(self, fact_id: int) -> bool:
        with self._db() as db:
            return db.execute("DELETE FROM facts WHERE id = ?", (fact_id,)).rowcount > 0

    def prompt(self, session: str, with_turns: bool = True) -> str:
        """Return facts and recent turns as prompt text, newest kept first when space runs out."""
        parts = []
        facts = self.facts()
        if facts:
            parts.append("Facts the user asked you to remember:\n" + "\n".join(f"- {fact['text']}" for fact in facts))
        kept: list[str] = []
        room = settings.HISTORY_CHARS
        for turn in reversed(self.turns(session, settings.HISTORY_TURNS) if with_turns else []):
            text = f"User: {turn['user'][:ANSWER_CHARS]}\nYou: {turn['ai'][:ANSWER_CHARS]}"
            if len(text) > room:
                break
            room -= len(text)
            kept.insert(0, text)
        if kept:
            parts.append("Earlier in this conversation:\n" + "\n\n".join(kept))
        return "\n\n".join(parts)


memory = Memory()
