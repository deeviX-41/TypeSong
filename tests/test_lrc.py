"""Tests del parser de marcas de tiempo (LRC)."""

from __future__ import annotations

from teclas.lrc import line_start_ms, parse_enhanced_lrc, parse_lrc, parse_ms


class TestParseMs:
    def test_minutes_and_seconds(self):
        assert parse_ms("01", "30", None) == 90_000
        assert parse_ms("00", "00", None) == 0

    def test_fraction_is_centiseconds(self):
        assert parse_ms("00", "12", "34") == 12_340
        assert parse_ms("00", "12", "3") == 12_300

    def test_fraction_none(self):
        assert parse_ms("02", "05", None) == 125_000


class TestParseLrc:
    def test_extracts_timestamps(self):
        text = "[00:12.34]First line\n[00:15.00]Second line"
        timed = parse_lrc(text)
        assert [t.time_ms for t in timed] == [12_340, 15_000]
        assert [t.text for t in timed] == ["First line", "Second line"]

    def test_ignores_metadata_tags(self):
        text = "[ti:Title]\n[ar:Artist]\n[00:12.34]Real line"
        timed = parse_lrc(text)
        assert len(timed) == 1
        assert timed[0].text == "Real line"

    def test_sorts_by_time(self):
        text = "[00:30.00]Later\n[00:10.00]Earlier"
        timed = parse_lrc(text)
        assert [t.text for t in timed] == ["Earlier", "Later"]

    def test_skips_empty_lines(self):
        text = "[00:12.34]\n[00:15.00]Real"
        assert len(parse_lrc(text)) == 1

    def test_empty_input(self):
        assert parse_lrc("") == []
        assert parse_lrc("no timestamps here") == []


class TestParseEnhancedLrc:
    def test_extracts_words(self):
        text = "[00:12.34]<00:12.34>Hello <00:12.50>world <00:13.00>again"
        words = parse_enhanced_lrc(text)
        assert [w.text for w in words] == ["Hello", "world", "again"]
        assert words[0].time_ms == 12_340
        assert words[2].time_ms == 13_000

    def test_plain_lrc_has_no_words(self):
        assert parse_enhanced_lrc("[00:12.34]Hello world") == []


class TestLineStartMs:
    def test_finds_matching_line(self):
        timed = parse_lrc("[00:12.34]First line\n[00:20.00]Second line")
        assert line_start_ms(timed, "First line") == 12_340
        assert line_start_ms(timed, "second line") == 20_000

    def test_unknown_line_returns_minus_one(self):
        timed = parse_lrc("[00:12.34]First line")
        assert line_start_ms(timed, "Something else") == -1
