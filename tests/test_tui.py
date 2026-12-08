"""Tests de la interfaz, ejecutados en headless con ``run_test()``."""

from __future__ import annotations

import pytest

from teclas.app import TypeSongApp
from teclas.model import Line, Song
from teclas.store import Store

pytestmark = pytest.mark.asyncio


@pytest.fixture
def app(tmp_path):
    store = Store(tmp_path / "test.db")
    application = TypeSongApp(store=store)
    yield application
    store.close()


@pytest.fixture
def song() -> Song:
    s = Song(id="s1", artist="Eagles", title="Hotel California", duration=391)
    s.lines = [
        Line(english="You can check out any time you like", spanish="Puedes salir cuando quieras"),
        Line(english="On a seven-dollar and a half", spanish="Con un billete de siete y medio"),
    ]
    return s


async def test_app_starts_on_home(app):
    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.is_running
        assert app.title == "TypeSong"


async def test_builtin_palette_opens_and_closes(app):
    """Ctrl+P abre la paleta integrada de Textual."""
    async with app.run_test() as pilot:
        await pilot.press("ctrl+p")
        await pilot.pause()
        assert app.screen.__class__.__name__ == "CommandPalette"

        await pilot.press("escape")
        await pilot.pause()
        assert app.screen.__class__.__name__ != "CommandPalette"


async def test_custom_palette_opens_and_closes(app):
    """Ctrl+G abre la paleta propia de TypeSong."""
    async with app.run_test() as pilot:
        await pilot.press("ctrl+g")
        await pilot.pause()
        assert app.screen.__class__.__name__ == "PaletteScreen"

        await pilot.press("escape")
        await pilot.pause()
        assert app.screen.__class__.__name__ != "PaletteScreen"


async def test_search_screen_opens(app):
    async with app.run_test() as pilot:
        await pilot.press("ctrl+s")
        await pilot.pause()
        assert app.screen.__class__.__name__ == "SearchScreen"

        await pilot.press("escape")
        await pilot.pause()


async def test_library_screen_opens(app):
    async with app.run_test() as pilot:
        await pilot.press("ctrl+l")
        await pilot.pause()
        assert app.screen.__class__.__name__ == "LibraryScreen"

        await pilot.press("escape")
        await pilot.pause()


async def test_trainer_accepts_keys_and_advances(app, song, tmp_path):
    store = Store(tmp_path / "t2.db")
    store.install_song(song)

    from teclas.screens.trainer import TrainerScreen

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        target = song.lines[0].english
        for ch in target:
            await pilot.press(ch if ch != " " else "space")
        await pilot.pause()

        # La línea se completó y se avanzó a la siguiente.
        assert screen.index == 1
        assert screen.stats.chars_typed == len(target)
        assert screen.stats.errors == 0

        store.close()


async def test_trainer_handles_punctuation(app, tmp_path):
    """Las teclas con nombre (apostrophe, minus...) deben capturarse."""
    store = Store(tmp_path / "t4.db")
    from teclas.model import Line, Song
    from teclas.screens.trainer import TrainerScreen

    song = Song(id="p1", artist="A", title="B")
    song.lines = [Line(english="Don't stop-me ('x')", spanish="traduccion")]

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        for ch in song.lines[0].english:
            await pilot.press(ch if ch != " " else "space")
        await pilot.pause()

        assert screen.index == 1
        assert screen.stats.errors == 0

        store.close()


async def test_trainer_backspace_removes_char(app, tmp_path):
    store = Store(tmp_path / "t5.db")
    from teclas.model import Line, Song
    from teclas.screens.trainer import TrainerScreen

    song = Song(id="b1", artist="A", title="B")
    song.lines = [Line(english="abc", spanish="abc")]

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        await pilot.press("a")
        await pilot.press("z")
        await pilot.press("backspace")
        await pilot.pause()

        assert screen.typed == "a"
        store.close()


async def test_trainer_counts_errors(app, song, tmp_path):
    store = Store(tmp_path / "t3.db")
    from teclas.screens.trainer import TrainerScreen

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        # Escribimos una letra equivocada a propósito.
        await pilot.press("z")
        await pilot.pause()
        assert screen.stats.errors == 1
        assert screen.typed == "z"

        store.close()


async def test_trainer_computes_word_pairing(app, tmp_path):
    """El emparejamiento palabra a palabra se calcula en segundo plano."""
    store = Store(tmp_path / "t6.db")
    from teclas.model import Line, Song
    from teclas.screens.trainer import TrainerScreen

    song = Song(id="w1", artist="A", title="B")
    song.lines = [Line(english="clean your looks", spanish="limpiar tu apariencia")]

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        # El emparejamiento es asíncrono: damos tiempo al worker.
        for _ in range(10):
            await pilot.pause()

        assert screen._pairing, "el emparejamiento debería haberse calculado"
        assert len(screen._pairing) == 3
        store.close()


async def test_library_enter_on_filter_opens_trainer(app):
    """El Enter en el filtro debe abrir el trainer (el Input se come la tecla)."""
    song = Song(id="l1", artist="Eagles", title="Hotel California")
    song.lines = [Line(english="You can check out", spanish="Puedes salir")]
    app.store.install_song(song)

    async with app.run_test() as pilot:
        await pilot.press("ctrl+l")
        await pilot.pause()

        # El filtro tiene el foco: se escribe y se pulsa Enter.
        await pilot.press("h", "o", "t", "e", "l")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()

        assert app.screen.__class__.__name__ == "TrainerScreen"


async def test_trainer_rhythm_mode(app):
    """F2 activa la barra de ritmo en canciones con marcas de tiempo."""
    from textual.widgets import Label

    from teclas.lrc import TimedLine
    from teclas.model import Line, Song
    from teclas.screens.trainer import TrainerScreen

    song = Song(id="r1", artist="A", title="B", duration=161, synced=True)
    song.lines = [Line(english="First line here", spanish="Primera linea")]
    song.timed = [TimedLine(180, "First line here"), TimedLine(2350, "Other line")]

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        assert not screen.rhythm
        await pilot.press("f2")
        await pilot.pause()
        assert screen.rhythm

        rhythm = screen.query_one("#rhythm", Label)
        assert rhythm.render().plain != ""


async def test_trainer_blocks_on_error_until_backspace(app):
    """Un error bloquea el teclado hasta corregirlo con Backspace."""
    from teclas.model import Line, Song
    from teclas.screens.trainer import TrainerScreen

    song = Song(id="b2", artist="A", title="B")
    song.lines = [Line(english="clean", spanish="limpiar")]

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        await pilot.press("c")
        await pilot.press("Z")  # error
        await pilot.pause()
        assert screen.typed == "cZ"
        assert screen._is_blocked("clean")
        assert screen.stats.errors == 1

        # Bloqueado: lo que se escriba se ignora.
        for ch in "lean":
            await pilot.press(ch)
        await pilot.pause()
        assert screen.typed == "cZ"

        # Backspace desbloquea y ya se puede seguir.
        await pilot.press("backspace")
        await pilot.pause()
        assert screen.typed == "c"
        assert not screen._is_blocked("clean")

        await pilot.press("l")
        await pilot.pause()
        assert screen.typed == "cl"


async def test_trainer_error_is_counted_once(app):
    """El error se cuenta una vez, no por cada tecla ignorada después."""
    from teclas.model import Line, Song
    from teclas.screens.trainer import TrainerScreen

    song = Song(id="b3", artist="A", title="B")
    song.lines = [Line(english="abc", spanish="abc")]

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        await pilot.press("Z")
        for _ in range(5):
            await pilot.press("x")
        await pilot.pause()

        assert screen.stats.errors == 1
        assert screen.typed == "Z"


async def test_trainer_word_index_after_space(app):
    """Tras escribir un espacio, la palabra en curso es la siguiente."""
    from textual.widgets import Label

    from teclas.model import Line, Song
    from teclas.screens.trainer import TrainerScreen

    song = Song(id="w2", artist="A", title="B")
    song.lines = [Line(english="clean your looks", spanish="limpiar tu apariencia")]

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        # Emparejamiento fijo para no depender de la red.
        screen._pairing = [("clean", 0), ("your", 1), ("looks", 2)]

        # Escribimos "clean " (con espacio): la palabra en curso es la 2.
        screen.typed = "clean "
        screen._redraw()
        await pilot.pause()

        es = screen.query_one("#line-es", Label)
        spans = es.render().spans
        # "limpiar" ya escrita (tenue) y "tu" en curso (viva): 2 spans.
        assert len(spans) == 2

        # Sin el espacio, la palabra en curso sigue siendo la primera.
        screen.typed = "clean"
        screen._redraw()
        await pilot.pause()
        assert len(screen.query_one("#line-es", Label).render().spans) == 1


async def test_trainer_highlight_is_cumulative(app):
    """El resaltado crece a medida que se escribe."""
    from textual.widgets import Label

    from teclas.model import Line, Song
    from teclas.screens.trainer import TrainerScreen

    song = Song(id="w3", artist="A", title="B")
    song.lines = [Line(english="one two three", spanish="uno dos tres")]

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()
        screen._pairing = [("one", 0), ("two", 1), ("three", 2)]

        counts = []
        for typed in ["", "one ", "one two ", "one two three"]:
            screen.typed = typed
            screen._redraw()
            await pilot.pause()
            counts.append(len(screen.query_one("#line-es", Label).render().spans))

        assert counts == [0, 2, 3, 3]


async def test_search_enter_waits_for_pending_search(app):
    """Enter sin resultados cargados espera la búsqueda en vez de ignorarse."""
    from textual.widgets import Input, Static

    from teclas.screens.search import SearchScreen

    async with app.run_test() as pilot:
        screen = SearchScreen(app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        screen.query_one("#query", Input).value = "teenagers"
        await pilot.pause()

        # Aún no hay resultados: antes esto no hacía nada.
        assert screen.results == []
        await pilot.press("enter")
        await pilot.pause()

        status = screen.query_one("#status", Static).render().plain
        assert status  # ahora sí informa de algo


async def test_search_enter_without_query_reports(app):
    """Enter sin haber buscado avisa, en vez de callarse."""
    from textual.widgets import Static

    from teclas.screens.search import SearchScreen

    async with app.run_test() as pilot:
        screen = SearchScreen(app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        await pilot.press("enter")
        await pilot.pause()

        status = screen.query_one("#status", Static).render().plain
        assert "No hay resultados" in status


async def test_search_ignores_enter_while_installing(app):
    """Enter repetido no debe relanzar la instalación."""
    from teclas.screens.search import SearchScreen

    async with app.run_test() as pilot:
        screen = SearchScreen(app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        screen._installing = True
        calls = []
        screen._start_install = lambda res: calls.append(res)

        await pilot.press("enter")
        await pilot.pause()

        assert calls == []
