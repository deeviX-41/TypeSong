"""Tests de las piezas puras (sin red)."""

from __future__ import annotations

from teclas.lyrics import clean_lines
from teclas.model import Line, Song
from teclas.search import clean_title
from teclas.stats import TypingStats
from teclas.translate import _chunk, _unquote


class TestCleanTitle:
    def test_removes_noise_groups(self):
        assert clean_title("Teenagers (Official Music Video) [4K]") == "Teenagers"
        assert clean_title("Song (Remastered 2011)") == "Song"
        assert clean_title("Clocks (feat. Someone)") == "Clocks"

    def test_keeps_legitimate_content(self):
        assert clean_title("Shape of You") == "Shape of You"
        assert clean_title("Young Americans (Acoustic)") == "Young Americans"

    def test_truncates_unclosed_bracket(self):
        assert clean_title("Teenagers (Live in Mexico") == "Teenagers"

    def test_strips_artist_prefix_only_when_matching(self):
        assert clean_title("My Chemical Romance - Teenagers", "My Chemical Romance") == "Teenagers"
        # El prefijo no coincide con el artista: no se toca.
        assert clean_title("Some Song - Part Two", "Other Artist") == "Some Song - Part Two"

    def test_never_returns_empty(self):
        assert clean_title("!!!") == "!!!"
        assert clean_title("") == ""


class TestCleanLines:
    def test_drops_lrc_metadata(self):
        raw = "[ti:My Chemical Romance]\n[ar:Teenagers]\n[by:]\n\nReal line\n"
        assert clean_lines(raw) == ["Real line"]

    def test_drops_section_markers(self):
        raw = "[Chorus]\nHello\n[Verse 2]\nWorld"
        assert clean_lines(raw) == ["Hello", "World"]

    def test_drops_credits(self):
        raw = "Real line\n- My Chemical Romance\nWritten by someone"
        assert clean_lines(raw) == ["Real line"]

    def test_keeps_real_content(self):
        assert clean_lines("They're gonna clean up your looks") == [
            "They're gonna clean up your looks"
        ]

    def test_normalizes_line_endings(self):
        assert clean_lines("a\r\nb\rc") == ["a", "b", "c"]


class TestChunk:
    def test_respects_limit(self):
        lines = ["x" * 100 for _ in range(10)]
        chunks = _chunk(lines, 250)
        assert all(len("\n".join(c)) <= 250 for c in chunks)
        # Sin perder ni duplicar líneas.
        assert [line for c in chunks for line in c] == lines

    def test_single_line_longer_than_limit(self):
        lines = ["y" * 500]
        chunks = _chunk(lines, 250)
        assert [line for c in chunks for line in c] == lines


class TestUnquote:
    def test_removes_wrapping_quotes(self):
        assert _unquote("'Porque éramos'") == "Porque éramos"
        assert _unquote('"Porque éramos"') == "Porque éramos"
        assert _unquote("Porque éramos") == "Porque éramos"


class TestStats:
    def test_counts_correct_and_wrong(self):
        stats = TypingStats()
        for ch in "abc":
            stats.key(correct=(ch != "b"))
        assert stats.chars_typed == 3
        assert stats.chars_correct == 2
        assert stats.errors == 1
        assert stats.accuracy == pytest_approx(2 / 3 * 100)

    def test_empty_is_perfect(self):
        stats = TypingStats()
        assert stats.accuracy == 100.0
        assert stats.errors == 0


def pytest_approx(value: float) -> float:
    """Comparador de floats con tolerancia."""
    class _Approx:
        def __eq__(self, other: object) -> bool:
            return abs(value - other) < 0.01  # type: ignore[operator]

    return _Approx()  # type: ignore[return-value]


class TestModel:
    def test_song_display_and_duration(self):
        song = Song(id="1", artist="Eagles", title="Hotel California", duration=391)
        assert song.display == "Eagles - Hotel California"
        assert song.duration_mm_ss() == "6:31"

    def test_translated_count(self):
        song = Song(id="1", artist="A", title="B")
        song.lines = [Line(english="one", spanish="uno"), Line(english="two")]
        assert song.translated_count == 1
        assert song.total_lines == 2
