"""Descarga y limpieza de letras.

Dos fuentes:

* **lrclib** — principal. Devuelve la letra y opcionalmente marcas de tiempo
  sincronizadas (LRC), útiles para seguir el ritmo de la canción.
* **lyrics.ovh** — respaldo cuando lrclib no encuentra la canción.

Ambas devuelven letra "cruda" que hay que limpiar: etiquetas LRC
(``[ti:...]``, ``[ar:...]``), marcadores de sección (``[Chorus]``) y líneas
de crédito al final.
"""

from __future__ import annotations

import re

from .http import Http
from .model import Line, Song

LRCLIB_GET = "https://lrclib.net/api/get"
LRCLIB_GET_ID = "https://lrclib.net/api/get/{id}"
LYRICS_OVH = "https://api.lyrics.ovh/v1/{artist}/{title}"

# Etiquetas de metadatos LRC
_LRC_META = re.compile(r"^\[(ti|ar|al|by|offset|length|re|ve|au|la|sign|lyrics|artist):", re.I)
# Marcadores de sección entre corchetes: [Chorus], [Verse 2], [Bridge]
_SECTION = re.compile(r"^\[(chorus|verse|bridge|intro|outro|hook|rap|refrain|interlude|instrumental)", re.I)
# Créditos al final: "- Ed Sheeran", "Written by X"
_CREDIT = re.compile(
    r"^[\(\[]?\s*[\)\]]?\s*[-–—]?\s*(lyrics?|lyricist|written by|produced by|composer|"
    r"feat\.?|featuring|.*music video.*|all rights reserved)\b.*$",
    re.IGNORECASE,
)
# Línea de crédito con guion inicial: "- My Chemical Romance"
_DASH_CREDIT = re.compile(r"^\s*[-–—]\s+[A-Za-z].{0,80}$")
# Líneas claramente basura: solo puntuación o números
_NOISE_LINE = re.compile(r"^[\W_]*\d*[\W_]*$")


def clean_lines(raw: str) -> list[str]:
    """Limpia la letra cruda: quita etiquetas, secciones, créditos y vacíos."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    out: list[str] = []
    for line in text.split("\n"):
        s = line.strip()
        if not s:
            continue
        if _LRC_META.match(s):
            continue
        if _SECTION.match(s):
            continue
        if s.startswith("[") and s.endswith("]"):
            continue
        if _CREDIT.match(s):
            continue
        if _DASH_CREDIT.match(s):
            continue
        if _NOISE_LINE.match(s):
            continue
        out.append(s)
    return out


def _song_id(artist: str, title: str) -> str:
    """Identificador estable y legible de una canción."""
    slug = re.sub(r"[^a-z0-9]+", "-", f"{artist}-{title}".lower()).strip("-")
    return slug[:120]


def fetch_from_lrclib(http: Http, artist: str, title: str, lrclib_id: str = "") -> Song | None:
    """Descarga la letra de lrclib. Devuelve ``None`` si no la encuentra."""
    if lrclib_id:
        data = http.get_json(LRCLIB_GET_ID.format(id=lrclib_id))
    else:
        data = http.get_json(
            LRCLIB_GET, {"artist_name": artist, "track_name": title}
        )
    if not isinstance(data, dict) or not data.get("plainLyrics"):
        return None

    raw = data.get("plainLyrics") or ""
    lines = [Line(english=text) for text in clean_lines(raw)]
    if not lines:
        return None

    from .lrc import parse_lrc

    synced_raw = data.get("syncedLyrics") or ""
    timed = parse_lrc(synced_raw) if synced_raw else []

    return Song(
        id=str(data.get("id") or _song_id(artist, title)),
        artist=(data.get("artistName") or artist).strip(),
        title=(data.get("trackName") or title).strip(),
        album=(data.get("albumName") or "").strip(),
        duration=int(data.get("duration") or 0),
        source="lrclib",
        lines=lines,
        synced=bool(timed),
        timed=timed,
    )


def fetch_from_ovh(http: Http, artist: str, title: str) -> Song | None:
    """Descarga la letra de lyrics.ovh (respaldo)."""
    data = http.get_json(
        LYRICS_OVH.format(artist=artist, title=title)
    )
    if not isinstance(data, dict) or not data.get("lyrics"):
        return None

    lines = [Line(english=text) for text in clean_lines(data["lyrics"])]
    if not lines:
        return None

    return Song(
        id=_song_id(artist, title),
        artist=artist,
        title=title,
        source="lyrics.ovh",
        lines=lines,
    )


def fetch_song(http: Http, artist: str, title: str, lrclib_id: str = "") -> Song | None:
    """Descarga la letra probando lrclib y luego lyrics.ovh."""
    song = fetch_from_lrclib(http, artist, title, lrclib_id=lrclib_id)
    if song is not None:
        return song
    return fetch_from_ovh(http, artist, title)
