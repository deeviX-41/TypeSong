"""Modelos de datos de TypeSong."""

from __future__ import annotations

from dataclasses import dataclass, field

from .lrc import TimedLine


@dataclass(slots=True)
class Line:
    """Una línea de la letra con su traducción al español.

    ``english`` y ``spanish`` guardan exactamente el mismo número de saltos de
    línea, de modo que la línea *i* en inglés corresponde a la línea *i* en
    español. Ese alineado exacto es la base del trainer.
    """

    english: str
    spanish: str = ""
    index: int = 0

    @property
    def is_translated(self) -> bool:
        return bool(self.spanish.strip())

    @property
    def word_count(self) -> int:
        return len(self.english.split())


@dataclass(slots=True)
class Song:
    """Una canción instalada en la biblioteca local."""

    id: str
    artist: str
    title: str
    album: str = ""
    genre: str = ""
    duration: int = 0  # segundos
    source: str = ""  # de dónde salió la letra: "lrclib", "lyrics.ovh"
    lines: list[Line] = field(default_factory=list)
    synced: bool = False  # ¿tiene marcas de tiempo?
    timed: list[TimedLine] = field(default_factory=list)  # letra con tiempos

    def line_start_ms(self, line: Line) -> int:
        """Marca de tiempo de una línea (ms desde el inicio), o -1."""
        from .lrc import line_start_ms

        return line_start_ms(self.timed, line.english)

    @property
    def display(self) -> str:
        return f"{self.artist} - {self.title}"

    @property
    def translated_count(self) -> int:
        return sum(1 for line in self.lines if line.is_translated)

    @property
    def total_lines(self) -> int:
        return len(self.lines)

    def duration_mm_ss(self) -> str:
        return f"{self.duration // 60}:{self.duration % 60:02d}"


@dataclass(slots=True)
class SearchResult:
    """Candidato de búsqueda, antes de instalar."""

    artist: str
    title: str
    album: str = ""
    genre: str = ""
    duration: int = 0
    lrclib_id: str = ""

    @property
    def display(self) -> str:
        return f"{self.artist} - {self.title}"


@dataclass(slots=True)
class Record:
    """Marca personal de velocidad para una canción."""

    song_id: str
    wpm: float
    accuracy: float
    errors: int
    lines_done: int
    played_at: str = ""
