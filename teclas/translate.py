"""Traducción EN→ES.

Punto clave del proyecto: **el alineado de línea es exacto**.

En vez de traducir línea por línea (lo que produce-database desalineaciones
cuando el traductor reordena o condensa la frase), se traduce el *verso
completo* en una sola llamada. Los dos traductores conserves los saltos de
línea de la entrada, así que la línea *i* de la salida corresponde a la línea
*i* de la entrada. Sin heurísticas.

Motores (ambos sin API key):

* **Google** (``clients5.google.com/translate_a/t``) — principal. Mejor calidad
  y además *descensura* las groserías, que es lo que queremos aquí.
* **MyMemory** — respaldo, con un punto de partida claro si Google falla.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable

from .http import Http

GOOGLE_URL = "https://clients5.google.com/translate_a/t"
MYMEMORY_URL = "https://api.mymemory.translated.net/get"

# Límite de longitud de consulta de MyMemory
MYMEMORY_MAX = 450
GOOGLE_MAX = 1800

# Etiquetas que algunos traductores devuelven envueltas en comillas simples
_QUOTES = ("'", '"')


class TranslationError(RuntimeError):
    """Fallo al traducir un fragmento."""


def _unquote(text: str) -> str:
    t = text.strip()
    for q in _QUOTES:
        if len(t) > 1 and t.startswith(q) and t.endswith(q):
            t = t[1:-1]
    return t.strip()


def translate_google(http: Http, text: str) -> str:
    """Traduce con el endpoint de Google. Preserva los saltos de línea."""
    data = http.get_json(
        GOOGLE_URL,
        {"client": "dict-chrome-ex", "sl": "en", "tl": "es", "q": text},
    )
    if not isinstance(data, list) or not data:
        raise TranslationError("respuesta vacía de Google")
    try:
        out = "".join(seg[0] for seg in data[0] if seg and seg[0])
    except (TypeError, IndexError) as exc:
        raise TranslationError(f"formato inesperado: {exc}") from exc
    if not out.strip():
        raise TranslationError("traducción vacía")
    return out


def translate_mymemory(http: Http, text: str) -> str:
    """Traduce con MyMemory. Preserva los saltos de línea."""
    data = http.get_json(MYMEMORY_URL, {"q": text, "langpair": "en|es"})
    if not isinstance(data, dict) or data.get("responseStatus") != 200:
        details = (data or {}).get("responseDetails") or "desconocido"
        raise TranslationError(f"MyMemory: {details}")
    out = data.get("responseData", {}).get("translatedText", "")
    if not out.strip():
        raise TranslationError("MyMemory: traducción vacía")
    return out


# Motores por orden de preferencia: (nombre, función, límite de longitud)
ENGINES: list[tuple[str, Callable[[Http, str], str], int]] = [
    ("google", translate_google, GOOGLE_MAX),
    ("mymemory", translate_mymemory, MYMEMORY_MAX),
]


def _chunk(lines: list[str], max_len: int) -> list[list[str]]:
    """Agrupa líneas en bloques que quepan en el límite del motor."""
    chunks: list[list[str]] = []
    current: list[str] = []
    size = 0
    for line in lines:
        add = len(line) + 1
        if current and size + add > max_len:
            chunks.append(current)
            current, size = [], 0
        current.append(line)
        size += add
    if current:
        chunks.append(current)
    return chunks


def translate_lines(
    http: Http,
    lines: list[str],
    engine: str = "google",
    on_progress: Callable[[int, int], None] | None = None,
) -> list[str]:
    """Traduce una lista de líneas y devuelve la lista traducida.

    Se traduce verso a verso (bloques de líneas que quepan en el límite del
    motor). Si un motor devuelve un número de líneas distinto al de entrada,
    se reintenta ese bloque línea a línea; si aun así no cuadra, se rellena
    con la línea original para no romper el alineado.

    Devuelve listas de la misma longitud que la entrada.
    """
    by_name = {name: (fn, limit) for name, fn, limit in ENGINES}
    if engine not in by_name:
        raise ValueError(f"motor desconocido: {engine}")
    fn, max_len = by_name[engine]

    blocks = _chunk(lines, max_len)
    translated: list[str] = []
    done = 0

    for block in blocks:
        text = "\n".join(block)
        out = _translate_block(http, fn, text, block)
        translated.extend(out)
        done += 1
        if on_progress:
            on_progress(done, len(blocks))

    return translated


def _translate_block(
    http: Http, fn: Callable[[Http, str], str], text: str, block: list[str]
) -> list[str]:
    """Traduce un bloque, garantizando que devuelva tantas líneas como recibió."""
    try:
        out = fn(http, text)
    except (TranslationError, Exception):  # noqa: BLE001 - probamos el plan B
        return _translate_line_by_line(http, fn, block)

    parts = out.split("\n")
    if len(parts) == len(block):
        return [_unquote(p) for p in parts]

    # El motor cambió el número de líneas: reintentamos una a una.
    return _translate_line_by_line(http, fn, block)


def _translate_line_by_line(
    http: Http, fn: Callable[[Http, str], str], block: list[str]
) -> list[str]:
    """Plan B: traducir cada línea por separado, alineadas por posición."""
    out: list[str] = []
    for line in block:
        try:
            one = fn(http, line)
            parts = one.split("\n")
            out.append(_unquote(parts[0]) if parts else line)
        except Exception:  # noqa: BLE001
            out.append(line)
        time.sleep(0.05)
    return out


def translate_song(
    http: Http,
    lines: list[str],
    engine: str = "google",
    cache: object | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> list[str]:
    """Traduce todas las líneas de una canción, usando caché por línea.

    ``cache`` debe exponer ``get_translation(key)`` y ``set_translation(key, text)``.
    """
    result: list[str] = []
    pending: list[int] = []
    keys: list[str] = []

    for idx, line in enumerate(lines):
        key = f"{idx}:{line}"
        keys.append(key)
        cached = cache.get_translation(key) if cache else None
        if cached:
            result.append(cached)
        else:
            result.append("")
            pending.append(idx)

    if not pending:
        return result

    subset = [lines[i] for i in pending]
    translated = translate_lines(http, subset, engine=engine, on_progress=on_progress)

    for idx, text in zip(pending, translated, strict=False):
        result[idx] = text
        if cache:
            cache.set_translation(keys[idx], text, engine)

    return result


def detect_language(text: str) -> str:
    """Detecta si un texto parece estar ya en español.

    Heurística simple: palabras funcionales españolas muy frecuentes.
    """
    words = re.findall(r"[a-záéíóúüñ]+", text.lower())
    if not words:
        return "unknown"
    spanish_markers = {
        "de", "la", "el", "los", "las", "que", "y", "en", "un", "una", "por",
        "con", "para", "es", "mi", "me", "te", "se", "su", "no", "más",
    }
    hits = sum(1 for w in words if w in spanish_markers)
    ratio = hits / len(words)
    return "es" if ratio > 0.25 else "en"
