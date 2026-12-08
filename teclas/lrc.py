"""Analisis de marcas de tiempo (LRC).

``lrclib`` devuelve los tiempos de cada línea, y a veces incluso de cada
palabra. Sirve para dos cosas:

* Mostrar el ritmo de la canción mientras practicas (la línea que toca).
* Saber cuánto dura cada línea, para estimar un ritmo de tecleo razonable.

El formato LRC es ``[mm:ss.xx] texto``, con una marca de tiempo por línea y
varias marcas opcionales en la misma línea.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

TIMESTAMP = re.compile(r"\[(\d+):(\d{2})(?:[.:](\d{1,3}))?\]")
WORD_TIMESTAMP = re.compile(r"<(\d+):(\d{2})(?:[.:](\d{1,3}))?>")


@dataclass(slots=True)
class TimedLine:
    """Una línea de la letra con su marca de tiempo."""

    time_ms: int
    text: str


@dataclass(slots=True)
class TimedWord:
    """Una palabra con su marca de tiempo (sincronización por palabra)."""

    time_ms: int
    text: str


def parse_ms(minutes: str, seconds: str, fraction: str | None) -> int:
    """Convierte ``[mm:ss.xx]`` a milisegundos."""
    ms = int(minutes) * 60_000 + int(seconds) * 1000
    if fraction:
        # ``.x`` son décimas, ``.xx`` centésimas, ``.xxx`` milésimas.
        ms += int(fraction.ljust(3, "0")[:3])
    return ms


def parse_lrc(text: str) -> list[TimedLine]:
    """Extrae las líneas con su marca de tiempo.

    Ignora las etiquetas de metadatos (``[ti:...]``, ``[ar:...]``...).
    """
    timed: list[TimedLine] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        stamps = TIMESTAMP.findall(raw)
        if not stamps:
            continue
        # El texto es lo que queda tras la última marca de tiempo.
        body = TIMESTAMP.sub("", raw).strip()
        if not body:
            continue
        minutes, seconds, fraction = stamps[0]
        timed.append(TimedLine(parse_ms(minutes, seconds, fraction), body))
    timed.sort(key=lambda t: t.time_ms)
    return timed


def parse_enhanced_lrc(text: str) -> list[TimedWord]:
    """Extrae las palabras con su marca de tiempo (formato ``<mm:ss.xx>``)."""
    words: list[TimedWord] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        stamps = WORD_TIMESTAMP.findall(raw)
        if not stamps:
            continue
        # Troceamos por las marcas de palabra.
        parts = WORD_TIMESTAMP.split(raw)
        # parts alterna: [antes, m, s, f, texto, m, s, f, texto, ...]
        for i in range(1, len(parts) - 3, 4):
            minutes, seconds, fraction = parts[i], parts[i + 1], parts[i + 2]
            word = parts[i + 3].strip()
            if not word:
                continue
            words.append(TimedWord(parse_ms(minutes, seconds, fraction), word))
    words.sort(key=lambda w: w.time_ms)
    return words


def line_start_ms(timed: list[TimedLine], text: str) -> int:
    """Marca de tiempo de una línea concreta de la letra (si se conoce)."""
    target = text.strip().lower()
    for item in timed:
        if item.text.strip().lower() == target:
            return item.time_ms
    return -1
