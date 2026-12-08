"""Búsqueda de canciones.

Dos fuentes con roles distintos:

* **iTunes Search API** — metadatos limpios (artista, título, álbum, género).
  Es el buscador principal: para "teenagers" devuelve primero
  *My Chemical Romance - Teenagers* con su álbum, sin ruido de versiones.
* **lrclib** — aporta la letra (y marcas de tiempo). Su buscador es más
  ruidoso, así que se usa como refuerzo cuando iTunes no afina.

Sin API keys.
"""

from __future__ import annotations

import re

from .http import Http
from .model import SearchResult

ITUNES_SEARCH = "https://itunes.apple.com/search"
LRCLIB_SEARCH = "https://lrclib.net/api/search"

# Contenido de un corchete que indica que es ruido, no parte del título.
_NOISE_WORDS = re.compile(
    r"^(official\s+)?(music\s+video|lyrics?|lyric\s+video|remaster(ed)?|"
    r"live|acoustic|instrumental|cover|tribute|explicit|clean|mono|stereo|"
    r"deluxe|bonus\s+track|version(ed)?|edit|mix|radio|single|album|ep|"
    r"hd|hq|4k|1080p|video|audio|feat\.?)\b",
    re.IGNORECASE,
)

# Paréntesis/corchetes balanceados, con su contenido.
_GROUP = re.compile(r"[\(\[]([^\)\]]*)[\)\]]")


def clean_title(title: str, artist: str = "") -> str:
    """Quita ruido de títulos tipo "Song [Official Music Video] [4K]".

    Solo se elimina un grupo cuando su contenido *completo* es ruido, para no
    romper títulos legítimos como "Young Americans (Acoustic)".

    ``artist`` permite quitar el prefijo redundante "Artista - Título" que
    traen algunos proveedores, sin cortar títulos que llevan un guion legítimo.
    """
    out = title.strip()

    # 1. Elimina grupos de ruido completos.
    changed = True
    while changed:
        changed = False
        for match in _GROUP.finditer(out):
            content = match.group(1).strip()
            if content and _NOISE_WORDS.match(content):
                out = (out[: match.start()] + " " + out[match.end() :]).strip()
                changed = True
                break

    # 2. Recorta desde un corchete sin cerrar: "Teenagers (Live in Mexico"
    out = re.split(r"[\(\[]", out)[0].strip()

    # 3. Quita sufijos pegados: "TeenagersEdit", "Teenagersin Mexico)"
    out = re.sub(r"(?i)\s*(edit|edit\d+|mix|version\d*)\s*$", "", out).strip()

    # 4. Prefijo redundante "Artista - Título". Solo si el prefijo coincide
    #    con el artista, para no romper títulos con guion legítimo.
    if artist and " - " in out:
        prefix, _, rest = out.partition(" - ")
        if _norm(prefix) == _norm(artist):
            out = rest.strip()

    return out or title.strip()


def _norm(text: str) -> str:
    """Clave de comparación: minúsculas, sin acentos ni puntuación."""
    import unicodedata

    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "", text)


def _dedup_key(result: SearchResult) -> tuple[str, str]:
    return (_norm(result.artist), _norm(result.title))


def search_itunes(http: Http, term: str, limit: int = 25) -> list[SearchResult]:
    """Busca en iTunes y devuelve candidatos deduplicados."""
    data = http.get_json(
        ITUNES_SEARCH,
        {"term": term, "limit": limit, "media": "music"},
    )
    if not isinstance(data, dict):
        return []

    results: list[SearchResult] = []
    for item in data.get("results", []):
        artist = (item.get("artistName") or "").strip()
        title = (item.get("trackName") or "").strip()
        if not artist or not title:
            continue
        results.append(
            SearchResult(
                artist=artist,
                title=clean_title(title, artist),
                album=(item.get("collectionName") or "").strip(),
                genre=(item.get("primaryGenreName") or "").strip(),
                duration=int(item.get("trackTimeMillis") or 0) // 1000,
            )
        )
    return results


def search_lrclib(http: Http, term: str, limit: int = 25) -> list[SearchResult]:
    """Busca en lrclib (letra + tiempos). Devuelve candidatos con su id."""
    data = http.get_json(LRCLIB_SEARCH, {"q": term})
    if not isinstance(data, list):
        return []

    results: list[SearchResult] = []
    for item in data:
        if item.get("instrumental"):
            continue
        artist = (item.get("artistName") or "").strip()
        title = (item.get("trackName") or "").strip()
        if not artist or not title:
            continue
        results.append(
            SearchResult(
                artist=artist,
                title=clean_title(title, artist),
                album=(item.get("albumName") or "").strip(),
                duration=int(item.get("duration") or 0),
                lrclib_id=str(item.get("id") or ""),
            )
        )
    return results[:limit]


def search(http: Http, term: str, limit: int = 25) -> list[SearchResult]:
    """Búsqueda combinada: iTunes aporta calidad, lrclib aporta cobertura.

    Se fusionan por artista+título normalizados. Cuando una misma canción
    aparece en ambas, se conserva la de iTunes (metadatos limpios) y se le
    añade el ``lrclib_id`` para poder descargar la letra.
    """
    itunes = search_itunes(http, term, limit=limit)
    lrclib = search_lrclib(http, term, limit=limit)

    merged: dict[tuple[str, str], SearchResult] = {}
    order: list[tuple[str, str]] = []

    for res in itunes:
        key = _dedup_key(res)
        if key not in merged:
            merged[key] = res
            order.append(key)

    for res in lrclib:
        key = _dedup_key(res)
        if key in merged:
            merged[key].lrclib_id = merged[key].lrclib_id or res.lrclib_id
            # Complementamos lo que falte con los datos de lrclib.
            if not merged[key].album:
                merged[key].album = res.album
            if not merged[key].duration:
                merged[key].duration = res.duration
        else:
            merged[key] = res
            order.append(key)

    return [merged[k] for k in order]
