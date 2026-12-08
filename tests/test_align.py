"""Tests del emparejamiento palabra a palabra (sin red)."""

from __future__ import annotations

from teclas.align import WordAligner, token_spans, tokenize


class FakeAligner(WordAligner):
    """Aligner con candidatos fijos, para no depender de la red."""

    def __init__(self, table: dict[str, list[str]]) -> None:
        self.table = table
        self._candidates: dict[str, list[str]] = {}

    def candidates(self, word: str) -> list[str]:
        return self.table.get(word, [])


class TestTokenSpans:
    def test_positions_match_original_text(self):
        text = "Van a limpiar tu apariencia."
        spans = token_spans(text)
        assert [s[0] for s in spans] == ["van", "a", "limpiar", "tu", "apariencia"]
        for _token, start, end in spans:
            assert text[start:end].lower() == _token

    def test_empty_text(self):
        assert token_spans("") == []

    def test_punctuation_is_not_a_token(self):
        assert [s[0] for s in token_spans("Hola, mundo!")] == ["hola", "mundo"]


class TestAlign:
    def test_exact_matches_are_anchors(self):
        aligner = FakeAligner({"clean": ["limpiar"], "looks": ["apariencia"]})
        pairs = aligner.align("clean your looks", "limpiar tu apariencia")
        assert pairs == [("clean", 0), ("your", 1), ("looks", 2)]

    def test_is_monotonic(self):
        """Los índices españoles nunca deben decrecer."""
        aligner = FakeAligner({"a": ["uno"], "c": ["tres"]})
        pairs = aligner.align("a b c d e", "uno dos tres cuatro cinco")
        idx = [p[1] for p in pairs]
        known = [i for i in idx if i is not None]
        assert known == sorted(known)

    def test_unmatched_word_does_not_steal_next(self):
        """Una palabra sin candidato no debe quedarse con la de su vecina."""
        # "citizen" no tiene candidato: "you" NO debe quedarse con "ciudadano".
        aligner = FakeAligner(
            {"to": ["para"], "make": ["hacer"], "of": ["de"], "you": ["ti"]}
        )
        pairs = aligner.align(
            "to make a citizen out of you", "para hacer de ti un ciudadano"
        )
        mapping = dict(pairs)
        assert mapping["you"] is not None
        es = tokenize("para hacer de ti un ciudadano")
        # "you" debe apuntar a "ti", no a "ciudadano".
        assert es[mapping["you"]] == "ti"

    def test_no_spanish_words(self):
        aligner = FakeAligner({"a": ["uno"]})
        assert aligner.align("a b c", "") == [("a", None), ("b", None), ("c", None)]

    def test_no_english_words(self):
        aligner = FakeAligner({})
        assert aligner.align("", "uno dos") == []

    def test_returns_one_entry_per_english_word(self):
        aligner = FakeAligner({"a": ["uno"]})
        pairs = aligner.align("a b c d", "uno dos tres")
        assert len(pairs) == 4
        assert [p[0] for p in pairs] == ["a", "b", "c", "d"]

    def test_indices_are_in_range(self):
        aligner = FakeAligner({"a": ["uno"]})
        es_len = len(tokenize("uno dos tres"))
        for _word, idx in aligner.align("a b c", "uno dos tres"):
            assert idx is None or 0 <= idx < es_len
