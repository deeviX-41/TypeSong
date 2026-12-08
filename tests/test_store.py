"""Tests de la base de datos local."""

from __future__ import annotations

import pytest

from teclas.model import Line, Record, Song
from teclas.store import Store


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "test.db") as s:
        yield s


def make_song(song_id: str = "s1") -> Song:
    song = Song(id=song_id, artist="Eagles", title="Hotel California", duration=391)
    song.lines = [
        Line(english="You can check out any time you like", spanish="Puedes salir cuando quieras"),
        Line(english="On a seven-dollar and a half", spanish="Con un billete de siete y medio"),
    ]
    return song


def test_install_and_fetch(store: Store):
    song = make_song()
    store.install_song(song)

    loaded = store.get_song("s1")
    assert loaded is not None
    assert loaded.display == "Eagles - Hotel California"
    assert loaded.total_lines == 2
    assert loaded.lines[0].spanish == "Puedes salir cuando quieras"


def test_reinstall_updates_lines(store: Store):
    store.install_song(make_song())
    song = make_song()
    song.lines = [Line(english="Only one line now", spanish="Solo una línea")]
    store.install_song(song)

    loaded = store.get_song("s1")
    assert loaded.total_lines == 1
    assert loaded.lines[0].spanish == "Solo una línea"


def test_list_and_remove(store: Store):
    store.install_song(make_song("s1"))
    store.install_song(make_song("s2"))
    assert len(store.list_songs()) == 2

    store.remove_song("s1")
    assert len(store.list_songs()) == 1
    assert store.get_song("s1") is None


def test_translation_cache(store: Store):
    assert store.get_translation("k") is None
    store.set_translation("k", "hola", "google")
    assert store.get_translation("k") == "hola"
    # Sobrescribe.
    store.set_translation("k", "adios", "google")
    assert store.get_translation("k") == "adios"


def test_records(store: Store):
    store.install_song(make_song())
    assert store.best_record("s1") is None

    store.add_record(Record(song_id="s1", wpm=42.0, accuracy=90, errors=3, lines_done=5))
    store.add_record(Record(song_id="s1", wpm=61.5, accuracy=95, errors=1, lines_done=6))

    best = store.best_record("s1")
    assert best is not None
    assert best.wpm == 61.5

    assert len(store.history("s1")) == 2
    stats = store.stats()
    assert stats["sessions"] == 2
    assert stats["best_wpm"] == 61.5
