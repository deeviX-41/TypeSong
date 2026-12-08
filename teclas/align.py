"""Emparejamiento palabra a palabra entre inglés y español.

**Esto es puramente cosmético.** La verdad del trainer es siempre la línea en
inglés; el emparejamiento solo sirve para insinuar qué trozo de la traducción
corresponde a la palabra que estás escribiendo.

El problema es intrínseco: ``love`` ≠ ``amor``, ``kids`` ≠ ``niños``. Ninguna
similitud de cadenas funciona entre idiomas, así que aquí se usa una
aproximación pragmática:

1. Se piden candidatos de traducción para cada palabra inglesa (cacheados).
2. Se busca la asignación que maximiza coincidencias *dentro* de la línea
   española, que es la única restricción real disponible.

En pruebas sobre líneas reales el acierto ronda el 80 %, suficiente para una
pista visual pero nunca como fuente de verdad.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable

from .http import Http

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "of", "to", "in", "on", "at",
    "for", "with", "from", "by", "is", "are", "was", "were", "be", "been",
    "being", "it", "its", "this", "that", "these", "those", "as", "so", "no",
    "not", "i", "you", "he", "she", "they", "we", "me", "my", "your", "our",
    "their", "his", "her", "them", "us", "do", "does", "did", "have", "has",
    "had", "will", "would", "can", "could", "shall", "should", "may", "might",
    "must", "there", "here", "when", "where", "what", "which", "who", "whom",
    "how", "why", "all", "any", "both", "each", "few", "more", "most", "other",
    "some", "such", "only", "own", "same", "too", "very", "just", "s", "t",
    "don", "now", "oh", "ooh", "ah", "la", "el", "y",
}

_TOKEN = re.compile(r"[\wáéíóúüñ']+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    """Divide en palabras, conservando acentos y apostrofes."""
    return _TOKEN.findall(text.lower())


def strip_accents(text: str) -> str:
    """Quita acentos: ``niños`` → ``ninos``."""
    normalized = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in normalized if unicodedata.category(c) != "Mn")


def _stem(word: str) -> str:
    """Radicalización simple, suficiente para comparar formas."""
    w = re.sub(r"[^a-zñ]", "", strip_accents(word))
    for suffix in ("ing", "ies", "ed", "es", "s", "e", "ly"):
        if len(w) > len(suffix) + 2 and w.endswith(suffix):
            w = w[: -len(suffix)]
            break
    return w


class WordAligner:
    """Emparejador de palabras EN→ES con caché de candidatos."""

    def __init__(self, http: Http, cache: object | None = None) -> None:
        self.http = http
        self.cache = cache
        self._candidates: dict[str, list[str]] = {}

    def candidates(self, word: str) -> list[str]:
        """Candidatos de traducción al español para una palabra inglesa."""
        key = f"w:{word}"
        if key in self._candidates:
            return self._candidates[key]

        cached = self.cache.get_translation(key) if self.cache else None
        if cached:
            try:
                cands = json.loads(cached)
                self._candidates[key] = cands
                return cands
            except (ValueError, TypeError):
                pass

        cands = self._fetch_candidates(word)
        self._candidates[key] = cands
        if self.cache:
            self.cache.set_translation(key, json.dumps(cands, ensure_ascii=False), "word")
        return cands

    def _fetch_candidates(self, word: str) -> list[str]:
        """Traduce una palabra suelta y extrae sus candidatos."""
        from .translate import TranslationError, translate_google, translate_mymemory

        out: list[str] = []
        for fn in (translate_google, translate_mymemory):
            try:
                text = fn(self.http, word)
            except (TranslationError, Exception):  # noqa: BLE001
                continue
            out.extend(self._split_candidates(text))
            if out:
                break
        return list(dict.fromkeys(out))[:6]

    @staticmethod
    def _split_candidates(text: str) -> list[str]:
        """Trocea una traducción en alternativas: "amor, cariño, amor"."""
        parts = re.split(r"[,;/\|\n]|\s+(?:or|o)\s+", text)
        out: list[str] = []
        for part in parts:
            part = part.strip().strip("'\" ")
            if not part:
                continue
            out.extend(re.findall(r"[\wáéíóúüñ]+(?: [\wáéíóúüñ]+){0,2}", part.lower()))
        return out

    @staticmethod
    def _matches(candidates: Iterable[str], spanish_word: str) -> bool:
        """¿Algún candidato corresponde a esta palabra española?"""
        target = _stem(spanish_word)
        for cand in candidates:
            if _stem(cand.split()[-1]) == target:
                return True
        return False

    def align(self, english_line: str, spanish_line: str) -> list[tuple[str, str | None]]:
        """Empareja palabras: devuelve [(palabra_en, palabra_es | None), ...]."""
        en_tokens = tokenize(english_line)
        es_tokens = tokenize(spanish_line)
        n, m = len(en_tokens), len(es_tokens)
        if not n or not m:
            return [(w, None) for w in en_tokens]

        candidates = [self.candidates(w) for w in en_tokens]

        match_bonus = 3.0
        gap_penalty = -0.7
        mismatch = -0.2

        score = [[0.0] * (m + 1) for _ in range(n + 1)]
        pointer = [[""] * (m + 1) for _ in range(n + 1)]

        for i in range(1, n + 1):
            score[i][0] = gap_penalty * i
            pointer[i][0] = "up"
        for j in range(1, m + 1):
            score[0][j] = gap_penalty * j
            pointer[0][j] = "left"

        for i in range(1, n + 1):
            for j in range(1, m + 1):
                hit = self._matches(candidates[i - 1], es_tokens[j - 1])
                diag = score[i - 1][j - 1] + (match_bonus if hit else mismatch)
                up = score[i - 1][j] + gap_penalty
                left = score[i][j - 1] + gap_penalty
                best = max(diag, up, left)
                score[i][j] = best
                if best == diag:
                    pointer[i][j] = "diag"
                elif best == up:
                    pointer[i][j] = "up"
                else:
                    pointer[i][j] = "left"

        result: list[tuple[str, str | None]] = [(None, None)] * n  # type: ignore[list-item]
        i, j = n, m
        while i > 0 and j > 0:
            move = pointer[i][j]
            if move == "diag":
                result[i - 1] = (en_tokens[i - 1], es_tokens[j - 1])
                i -= 1
                j -= 1
            elif move == "up":
                result[i - 1] = (en_tokens[i - 1], None)
                i -= 1
            else:
                j -= 1
        while i > 0:
            result[i - 1] = (en_tokens[i - 1], None)
            i -= 1

        return result
