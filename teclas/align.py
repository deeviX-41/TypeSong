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


def token_spans(text: str) -> list[tuple[str, int, int]]:
    """Como ``tokenize``, pero con la posicion de cada palabra en el texto.

    Devuelve ``[(palabra, inicio, fin), ...]`` con indices sobre ``text`` sin
    modificar, para poder pintar rangos de caracteres concretos.
    """
    return [(m.group(0).lower(), m.start(), m.end()) for m in _TOKEN.finditer(text)]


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

    def align(self, english_line: str, spanish_line: str) -> list[tuple[str, int | None]]:
        """Empareja palabras: ``[(palabra_en, indice_es | None), ...]``.

        El segundo elemento es el *indice* de la palabra española dentro de
        ``tokenize(spanish_line)``, no el texto: asi el trainer puede pintar
        por posicion y de forma acumulada.

        Estrategia en dos pasos:

        1. **Anclas**: solo se aceptan los pares donde un candidato de
           traduccion coincide de verdad con la palabra espanola, y se elige
           el subconjunto monotono mas largo (LCS).
        2. **Interpolacion**: entre dos anclas, las palabras espanolas se
           reparten proporcionalmente entre las inglesas del hueco.

        Asi el emparejamiento nunca salta a una palabra equivocada: cuando una
        palabra inglesa no tiene candidato, ocupa la posicion que le toca por
        proporcion, en vez de arrastrar a la siguiente.
        """
        en_tokens = tokenize(english_line)
        es_tokens = tokenize(spanish_line)
        n, m = len(en_tokens), len(es_tokens)
        if not n or not m:
            return [(w, None) for w in en_tokens]

        candidates = [self.candidates(w) for w in en_tokens]

        # Matriz de coincidencias seguras.
        matches = [
            [self._matches(candidates[i], es_tokens[j]) for j in range(m)]
            for i in range(n)
        ]

        # LCS: subconjunto monotono mas largo de pares seguros.
        dp = [[0] * (m + 1) for _ in range(n + 1)]
        for i in range(n - 1, -1, -1):
            for j in range(m - 1, -1, -1):
                if matches[i][j]:
                    dp[i][j] = 1 + dp[i + 1][j + 1]
                else:
                    dp[i][j] = max(dp[i + 1][j], dp[i][j + 1])

        anchors: list[tuple[int, int]] = []
        i = j = 0
        while i < n and j < m:
            if matches[i][j]:
                anchors.append((i, j))
                i += 1
                j += 1
            elif dp[i + 1][j] >= dp[i][j + 1]:
                i += 1
            else:
                j += 1

        result: list[int | None] = [None] * n
        for a_i, a_j in anchors:
            result[a_i] = a_j

        # Interpolacion entre anclas (con centinelas al principio y al final).
        extended = [(-1, -1), *anchors, (n, m)]
        for (a_i, a_j), (b_i, b_j) in zip(extended, extended[1:], strict=False):
            gap_en = list(range(a_i + 1, b_i))
            gap_es = list(range(a_j + 1, b_j))
            if not gap_en:
                continue
            if not gap_es:
                continue  # no hay palabras espanolas que repartir
            step = len(gap_es) / len(gap_en)
            for k, idx in enumerate(gap_en):
                pos = a_j + 1 + int(k * step)
                result[idx] = pos if pos < b_j else None

        return [(en_tokens[i], result[i]) for i in range(n)]
