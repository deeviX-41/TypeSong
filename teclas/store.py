"""Almacenamiento local: biblioteca, caché de traducciones y marcas de velocidad.

Todo vive en un único SQLite (``data/teclas.db``) para que una canción
instalada funcione sin red y se abra al instante.
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

from .model import Line, Record, Song

SCHEMA = """
CREATE TABLE IF NOT EXISTS songs (
    id          TEXT PRIMARY KEY,
    artist      TEXT NOT NULL,
    title       TEXT NOT NULL,
    album       TEXT DEFAULT '',
    genre       TEXT DEFAULT '',
    duration    INTEGER DEFAULT 0,
    source      TEXT DEFAULT '',
    synced      INTEGER DEFAULT 0,
    installed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lines (
    song_id  TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
    idx      INTEGER NOT NULL,
    english  TEXT NOT NULL,
    spanish  TEXT DEFAULT '',
    PRIMARY KEY (song_id, idx)
);

CREATE TABLE IF NOT EXISTS timed_lines (
    song_id  TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
    idx      INTEGER NOT NULL,
    time_ms  INTEGER NOT NULL,
    text     TEXT NOT NULL,
    PRIMARY KEY (song_id, idx)
);

CREATE TABLE IF NOT EXISTS translations (
    key        TEXT PRIMARY KEY,
    spanish   TEXT NOT NULL,
    engine    TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS records (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    song_id   TEXT NOT NULL,
    wpm       REAL NOT NULL,
    accuracy  REAL NOT NULL,
    errors    INTEGER NOT NULL,
    lines_done INTEGER NOT NULL,
    played_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_songs_artist ON songs(artist);
CREATE INDEX IF NOT EXISTS idx_records_song ON records(song_id);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    """Acceso a la base de datos local."""

    def __init__(self, path: Path | str | None = None) -> None:
        if path is None:
            path = Path(__file__).resolve().parent.parent / "data" / "teclas.db"
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # La app usa la base desde varios hilos (workers de Textual), así que
        # desactivamos la comprobación de hilo y serializamos con un lock.
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ---------------------------------------------------------------- songs

    def install_song(self, song: Song) -> None:
        """Guarda (o actualiza) una canción y todas sus líneas."""
        with self._lock:
            cur = self.conn.cursor()
            cur.execute(
                """INSERT INTO songs (id, artist, title, album, genre, duration, source, synced, installed_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                   artist=excluded.artist, title=excluded.title, album=excluded.album,
                   genre=excluded.genre, duration=excluded.duration, source=excluded.source,
                   synced=excluded.synced""",
                (
                    song.id,
                    song.artist,
                    song.title,
                    song.album,
                    song.genre,
                    song.duration,
                    song.source,
                    int(song.synced),
                    _now(),
                ),
            )
            cur.execute("DELETE FROM lines WHERE song_id = ?", (song.id,))
            cur.executemany(
                "INSERT INTO lines (song_id, idx, english, spanish) VALUES (?, ?, ?, ?)",
                [(song.id, i, line.english, line.spanish) for i, line in enumerate(song.lines)],
            )
            cur.execute("DELETE FROM timed_lines WHERE song_id = ?", (song.id,))
            cur.executemany(
                "INSERT INTO timed_lines (song_id, idx, time_ms, text) VALUES (?, ?, ?, ?)",
                [
                    (song.id, i, item.time_ms, item.text)
                    for i, item in enumerate(song.timed)
                ],
            )
            self.conn.commit()

    def get_song(self, song_id: str) -> Song | None:
        row = self.conn.execute("SELECT * FROM songs WHERE id = ?", (song_id,)).fetchone()
        if row is None:
            return None
        return self._hydrate(row)

    def _hydrate(self, row: sqlite3.Row) -> Song:
        lines = [
            Line(english=r["english"], spanish=r["spanish"], index=r["idx"])
            for r in self.conn.execute(
                "SELECT * FROM lines WHERE song_id = ? ORDER BY idx", (row["id"],)
            )
        ]
        from .lrc import TimedLine

        timed = [
            TimedLine(time_ms=ms, text=text)
            for ms, text in self.get_timed_lines(row["id"])
        ]
        return Song(
            id=row["id"],
            artist=row["artist"],
            title=row["title"],
            album=row["album"] or "",
            genre=row["genre"] or "",
            duration=row["duration"] or 0,
            source=row["source"] or "",
            lines=lines,
            synced=bool(row["synced"]),
            timed=timed,
        )

    def list_songs(self) -> list[Song]:
        rows = self.conn.execute("SELECT * FROM songs ORDER BY artist, title").fetchall()
        return [self._hydrate(r) for r in rows]

    def is_installed(self, song_id: str) -> bool:
        row = self.conn.execute("SELECT 1 FROM songs WHERE id = ?", (song_id,)).fetchone()
        return row is not None

    def remove_song(self, song_id: str) -> None:
        self.conn.execute("DELETE FROM lines WHERE song_id = ?", (song_id,))
        self.conn.execute("DELETE FROM songs WHERE id = ?", (song_id,))
        self.conn.commit()

    def set_timed_lines(self, song_id: str, timed: list[tuple[int, str]]) -> None:
        """Guarda las marcas de tiempo: [(ms, texto), ...]."""
        with self._lock:
            self.conn.execute("DELETE FROM timed_lines WHERE song_id = ?", (song_id,))
            self.conn.executemany(
                "INSERT INTO timed_lines (song_id, idx, time_ms, text) VALUES (?, ?, ?, ?)",
                [(song_id, i, ms, text) for i, (ms, text) in enumerate(timed)],
            )
            self.conn.commit()

    def get_timed_lines(self, song_id: str) -> list[tuple[int, str]]:
        rows = self.conn.execute(
            "SELECT time_ms, text FROM timed_lines WHERE song_id = ? ORDER BY idx", (song_id,)
        ).fetchall()
        return [(r["time_ms"], r["text"]) for r in rows]

    def set_translations(self, song_id: str, translations: dict[int, str]) -> None:
        with self._lock:
            cur = self.conn.cursor()
            cur.executemany(
                "UPDATE lines SET spanish = ? WHERE song_id = ? AND idx = ?",
                [(text, song_id, idx) for idx, text in translations.items()],
            )
            self.conn.commit()

    # ---------------------------------------------------------- translations

    def get_translation(self, key: str) -> str | None:
        row = self.conn.execute(
            "SELECT spanish FROM translations WHERE key = ?", (key,)
        ).fetchone()
        return row["spanish"] if row else None

    def set_translation(self, key: str, spanish: str, engine: str = "") -> None:
        with self._lock:
            self.conn.execute(
                """INSERT INTO translations (key, spanish, engine, created_at) VALUES (?, ?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET spanish=excluded.spanish, engine=excluded.engine""",
                (key, spanish, engine, _now()),
            )
            self.conn.commit()

    # --------------------------------------------------------------- records

    def add_record(self, record: Record) -> None:
        with self._lock:
            self.conn.execute(
                """INSERT INTO records (song_id, wpm, accuracy, errors, lines_done, played_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    record.song_id,
                    record.wpm,
                    record.accuracy,
                    record.errors,
                    record.lines_done,
                    record.played_at or _now(),
                ),
            )
            self.conn.commit()

    def best_record(self, song_id: str) -> Record | None:
        row = self.conn.execute(
            "SELECT * FROM records WHERE song_id = ? ORDER BY wpm DESC LIMIT 1", (song_id,)
        ).fetchone()
        if row is None:
            return None
        return Record(
            song_id=row["song_id"],
            wpm=row["wpm"],
            accuracy=row["accuracy"],
            errors=row["errors"],
            lines_done=row["lines_done"],
            played_at=row["played_at"],
        )

    def history(self, song_id: str, limit: int = 20) -> list[Record]:
        rows = self.conn.execute(
            "SELECT * FROM records WHERE song_id = ? ORDER BY id DESC LIMIT ?", (song_id, limit)
        ).fetchall()
        return [
            Record(
                song_id=r["song_id"],
                wpm=r["wpm"],
                accuracy=r["accuracy"],
                errors=r["errors"],
                lines_done=r["lines_done"],
                played_at=r["played_at"],
            )
            for r in rows
        ]

    def stats(self) -> dict[str, int | float]:
        row = self.conn.execute(
            "SELECT COUNT(*) n, AVG(wpm) avg_wpm, MAX(wpm) best FROM records"
        ).fetchone()
        return {
            "sessions": row["n"] or 0,
            "avg_wpm": round(row["avg_wpm"] or 0, 1),
            "best_wpm": round(row["best"] or 0, 1),
        }

    # -------------------------------------------------------------- settings

    def get_setting(self, key: str, default: str = "") -> str:
        row = self.conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            self.conn.execute(
                """INSERT INTO settings (key, value) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                (key, value),
            )
            self.conn.commit()
