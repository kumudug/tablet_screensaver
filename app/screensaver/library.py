"""The photo library: an index of every photo on the share, and the deck that decides
what to show next.

The deck works like a shuffled deck of cards. Every photo gets a random position.
Photos are dealt in that order and marked as shown in the current round. When every
photo has been shown, the round number goes up and the deck is shuffled again, so no
photo repeats until all of them have been seen. Photos added mid-round join the
current round at a random position.

All state lives in one SQLite file, so restarts of the server or the tablet never
lose the place in the deck.
"""

from __future__ import annotations

import random
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS photos (
    id          INTEGER PRIMARY KEY,
    path        TEXT NOT NULL UNIQUE,   -- path on the share, relative to SMB_PATH
    size        INTEGER NOT NULL,
    mtime       REAL NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending',  -- pending | ready | failed
    taken       TEXT,                   -- YYYY-MM-DD from EXIF, if known
    version     INTEGER NOT NULL DEFAULT 0,
    error       TEXT,
    deck_pos    REAL NOT NULL,
    shown_round INTEGER                 -- last round this photo was shown in
);
CREATE INDEX IF NOT EXISTS photos_deck ON photos (status, shown_round, deck_pos);
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT);
"""


@dataclass(frozen=True)
class Photo:
    id: int
    path: str
    taken: str | None
    version: int


@dataclass(frozen=True)
class Entry:
    path: str
    size: int
    mtime: float


class Library:
    def __init__(self, db_path: Path, photos_dir: Path):
        self.photos_dir = photos_dir
        self.photos_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()  # one connection, shared by the web and copy threads
        self._db = sqlite3.connect(db_path, check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---- state --------------------------------------------------------------

    def get_state(self, key: str, default: str | None = None) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def set_state(self, key: str, value: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO state (key, value) VALUES (?, ?) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def file_for(self, photo_id: int) -> Path:
        return self.photos_dir / f"{photo_id}.jpg"

    # ---- index --------------------------------------------------------------

    def reconcile(self, entries: list[Entry]) -> tuple[int, int, int]:
        """Bring the index in line with a complete listing of the share.

        Returns (added, changed, removed). New and changed photos become 'pending'.
        Photos no longer on the share are removed, with their small copies.
        """
        seen = {e.path: e for e in entries}
        added = changed = 0
        with self._lock:
            known = {
                path: (pid, size, mtime)
                for pid, path, size, mtime in self._db.execute("SELECT id, path, size, mtime FROM photos")
            }
            self._db.execute("BEGIN")
            for path, e in seen.items():
                old = known.get(path)
                if old is None:
                    self._db.execute(
                        "INSERT INTO photos (path, size, mtime, deck_pos) VALUES (?, ?, ?, ?)",
                        (path, e.size, e.mtime, random.random()),
                    )
                    added += 1
                elif old[1] != e.size or abs(old[2] - e.mtime) > 1:
                    self._db.execute(
                        "UPDATE photos SET size = ?, mtime = ?, status = 'pending', error = NULL WHERE id = ?",
                        (e.size, e.mtime, old[0]),
                    )
                    changed += 1
            gone = [(pid,) for path, (pid, _, _) in known.items() if path not in seen]
            self._db.executemany("DELETE FROM photos WHERE id = ?", gone)
            self._db.execute("COMMIT")
        for (pid,) in gone:
            self.file_for(pid).unlink(missing_ok=True)
        return added, changed, len(gone)

    def pending(self) -> list[tuple[int, str]]:
        """Photos still to be copied, oldest first so a long first copy is resumable."""
        with self._lock:
            return list(self._db.execute("SELECT id, path FROM photos WHERE status = 'pending' ORDER BY id"))

    def mark_ready(self, photo_id: int, taken: str | None) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE photos SET status = 'ready', taken = ?, error = NULL, version = version + 1 WHERE id = ?",
                (taken, photo_id),
            )

    def mark_failed(self, photo_id: int, error: str) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE photos SET status = 'failed', error = ? WHERE id = ?", (error[:500], photo_id)
            )

    # ---- deck ---------------------------------------------------------------

    def next_photo(self) -> Photo | None:
        """Deal the next photo and mark it shown. None while nothing has been copied yet."""
        with self._lock:
            round_ = int(self.get_state("round", "1"))
            row = self._next_in_round(round_)
            if row is None:
                if not self._db.execute("SELECT 1 FROM photos WHERE status = 'ready' LIMIT 1").fetchone():
                    return None
                round_ += 1
                self._shuffle()
                self.set_state("round", str(round_))
                row = self._next_in_round(round_)
            pid, path, taken, version = row
            self._db.execute("UPDATE photos SET shown_round = ? WHERE id = ?", (round_, pid))
            return Photo(pid, path, taken, version)

    def _next_in_round(self, round_: int):
        return self._db.execute(
            "SELECT id, path, taken, version FROM photos "
            "WHERE status = 'ready' AND (shown_round IS NULL OR shown_round < ?) "
            "ORDER BY deck_pos LIMIT 1",
            (round_,),
        ).fetchone()

    def _shuffle(self) -> None:
        ids = [pid for (pid,) in self._db.execute("SELECT id FROM photos")]
        self._db.executemany("UPDATE photos SET deck_pos = ? WHERE id = ?", [(random.random(), i) for i in ids])

    # ---- status -------------------------------------------------------------

    def status(self) -> dict:
        with self._lock:
            return self._status()

    def _status(self) -> dict:
        counts = dict(self._db.execute("SELECT status, count(*) FROM photos GROUP BY status").fetchall())
        round_ = int(self.get_state("round", "1"))
        shown = self._db.execute(
            "SELECT count(*) FROM photos WHERE status = 'ready' AND shown_round >= ?", (round_,)
        ).fetchone()[0]
        return {
            "photos_ready": counts.get("ready", 0),
            "photos_pending": counts.get("pending", 0),
            "photos_failed": counts.get("failed", 0),
            "round": round_,
            "shown_this_round": shown,
            "last_pass": self.get_state("last_pass"),
            "last_pass_result": self.get_state("last_pass_result"),
            "source_online": self.get_state("source_online") == "1",
            "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        }
