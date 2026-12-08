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

        # Ahora abrir una pista pasa por el modal de porcentaje.
        assert app.screen.__class__.__name__ == "PercentScreen"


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


async def test_trainer_does_not_block_on_error(app):
    """Un error no bloquea: se marca en rojo y se puede seguir escribiendo."""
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
        assert screen.stats.errors == 1

        # Se puede seguir escribiendo sin corregir, hasta el final de la línea.
        for ch in "lean":
            await pilot.press(ch)
        await pilot.pause()
        assert screen.typed == "cZlea"  # "clean" son 5 caracteres

        # Backspace sigue funcionando.
        await pilot.press("backspace")
        await pilot.pause()
        assert screen.typed == "cZle"


async def test_trainer_shows_typed_row(app):
    """La fila con lo escrito vuelve a estar visible."""
    from textual.widgets import Label

    from teclas.model import Line, Song
    from teclas.screens.trainer import TrainerScreen

    song = Song(id="b3", artist="A", title="B")
    song.lines = [Line(english="abc", spanish="abc")]

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        await pilot.press("a")
        await pilot.press("b")
        await pilot.pause()

        typed = screen.query_one("#typed", Label)
        assert typed.render().plain == "ab"


async def test_trainer_has_keybar(app):
    """Durante una pista se ven las teclas para salir o cambiar de pista."""
    from teclas.model import Line, Song
    from teclas.screens.trainer import TrainerScreen

    song = Song(id="b4", artist="A", title="B")
    song.lines = [Line(english="abc", spanish="abc")]

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        bar = screen.query_one("#keybar").render().plain
        assert "salir" in bar
        assert "saltar" in bar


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


# ------------------------------------------------------------ navegacion


async def test_library_focuses_list_and_enter_opens_percent_then_trainer(app):
    """El foco arranca en la lista, Enter abre porcentaje y Enter inicia."""
    from teclas.model import Line, Song

    song = Song(id="n1", artist="Eagles", title="Hotel California")
    song.lines = [Line(english="x", spanish="y")]
    app.store.install_song(song)

    async with app.run_test() as pilot:
        await pilot.press("ctrl+l")
        await pilot.pause()
        assert app.focused.__class__.__name__ == "ListView"

        await pilot.press("enter")
        await pilot.pause()
        assert app.screen.__class__.__name__ == "PercentScreen"

        await pilot.press("enter")
        await pilot.pause()
        assert app.screen.__class__.__name__ == "TrainerScreen"


async def test_library_slash_focuses_filter_and_esc_returns(app):
    """/ enfoca el filtro y Esc devuelve el foco a la lista."""
    from teclas.model import Line, Song

    song = Song(id="n2", artist="Eagles", title="Hotel California")
    song.lines = [Line(english="x", spanish="y")]
    app.store.install_song(song)

    async with app.run_test() as pilot:
        await pilot.press("ctrl+l")
        await pilot.pause()

        await pilot.press("slash")
        await pilot.pause()
        assert app.focused.__class__.__name__ == "Input"

        await pilot.press("escape")
        await pilot.pause()
        assert app.focused.__class__.__name__ == "ListView"


async def test_library_delete_asks_confirmation(app):
    """Borrar pide confirmación y se puede cancelar."""
    from teclas.model import Line, Song

    song = Song(id="n3", artist="Eagles", title="Hotel California")
    song.lines = [Line(english="x", spanish="y")]
    app.store.install_song(song)

    async with app.run_test() as pilot:
        await pilot.press("ctrl+l")
        await pilot.pause()

        await pilot.press("d")
        await pilot.pause()
        assert app.screen.__class__.__name__ == "ConfirmScreen"
        assert len(app.store.list_songs()) == 1

        await pilot.press("n")
        await pilot.pause()
        assert len(app.store.list_songs()) == 1


async def test_library_delete_confirmed_removes(app):
    """Confirmar con s borra la pista."""
    from teclas.model import Line, Song

    song = Song(id="n4", artist="Eagles", title="Hotel California")
    song.lines = [Line(english="x", spanish="y")]
    app.store.install_song(song)

    async with app.run_test() as pilot:
        await pilot.press("ctrl+l")
        await pilot.pause()

        await pilot.press("d")
        await pilot.pause()
        await pilot.press("s")
        await pilot.pause()

        assert len(app.store.list_songs()) == 0


async def test_search_arrows_move_selection_without_tab(app):
    """Con el foco en el cuadro, las flechas mueven la lista."""
    from textual.widgets import ListView

    from teclas.model import SearchResult
    from teclas.screens.search import SearchScreen

    async with app.run_test() as pilot:
        screen = SearchScreen(app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        screen.results = [
            SearchResult(artist="A", title="uno"),
            SearchResult(artist="B", title="dos"),
            SearchResult(artist="C", title="tres"),
        ]
        screen._render_results()
        await pilot.pause()

        view = screen.query_one("#results", ListView)
        assert view.index == 0
        assert app.focused.__class__.__name__ == "Input"

        await pilot.press("down")
        await pilot.pause()
        assert view.index == 1
        # El foco no se mueve: se puede seguir escribiendo.
        assert app.focused.__class__.__name__ == "Input"

        await pilot.press("up")
        await pilot.pause()
        assert view.index == 0


async def test_search_enter_installs_selected(app):
    """Enter instala lo seleccionado, no siempre lo primero."""
    from teclas.model import SearchResult
    from teclas.screens.search import SearchScreen

    async with app.run_test() as pilot:
        screen = SearchScreen(app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()

        screen.results = [
            SearchResult(artist="A", title="uno"),
            SearchResult(artist="B", title="dos"),
        ]
        screen._render_results()
        await pilot.pause()

        picked = []
        screen._start_install = lambda res: picked.append(res.title)

        await pilot.press("down")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()

        assert picked == ["dos"]


async def test_every_screen_has_keybar(app):
    """Todas las pantallas muestran sus teclas."""
    from teclas.model import Line, Song
    from teclas.screens.search import SearchScreen
    from teclas.screens.trainer import TrainerScreen

    song = Song(id="k1", artist="A", title="B")
    song.lines = [Line(english="abc", spanish="abc")]
    app.store.install_song(song)

    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.screen.query("#home-keybar")

        await pilot.press("ctrl+l")
        await pilot.pause()
        assert app.screen.query("#keybar")
        await pilot.press("escape")
        await pilot.pause()

        screen = SearchScreen(app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()
        assert screen.query("#keybar")
        screen.dismiss()
        await pilot.pause()

        trainer = TrainerScreen(song, app.store, app.http)
        await app.push_screen(trainer)
        await pilot.pause()
        assert trainer.query("#keybar")


async def test_library_filter_placeholder_is_visible(app):
    """El placeholder del filtro debe verse: un padding lo recortaba."""
    from textual.widgets import Input

    from teclas.model import Line, Song

    song = Song(id="f1", artist="Eagles", title="Hotel California")
    song.lines = [Line(english="x", spanish="y")]
    app.store.install_song(song)

    async with app.run_test() as pilot:
        await pilot.press("ctrl+l")
        await pilot.pause()

        field = app.screen.query_one("#filter", Input)
        # Si la altura útil es 0, el placeholder se recorta y no se ve.
        assert field.size.height >= 1
        assert "/ para filtrar" in field.render_line(0).text

async def test_trainer_escape_exits(app):
    """Esc sale del trainer (antes se escribía como texto)."""
    from teclas.model import Line, Song
    from teclas.screens.trainer import TrainerScreen

    song = Song(id="e1", artist="A", title="B")
    song.lines = [Line(english="abc", spanish="abc")]

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()
        await pilot.press("a")
        await pilot.pause()
        await pilot.press("escape")
        await pilot.pause()
        assert app.screen.__class__.__name__ == "HomeScreen"
        assert screen.typed == "a"  # Esc no debe escribirse


async def test_trainer_percent_limits_lines(app):
    """El porcentaje limita cuántas líneas se practican."""
    from teclas.model import Line, Song
    from teclas.screens.trainer import TrainerScreen

    song = Song(id="p1", artist="A", title="B")
    song.lines = [Line(english=f"l{i}", spanish=f"s{i}") for i in range(10)]

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, app.store, app.http, percent=20)
        await app.push_screen(screen)
        await pilot.pause()
        assert screen.limit == 2
        assert "20%" in screen.query_one("#progress-label").render().plain

        for c in "l0":
            await pilot.press(c)
        await pilot.pause()
        for c in "l1":
            await pilot.press(c)
        await pilot.pause()
        assert screen.index == 2
        # sesión completada en 2/10
        plain = screen.query_one("#progress-label").render().plain
        assert "2/10" in plain


async def test_percent_modal_default_and_save(app):
    """El modal usa 25% por defecto y guarda la elección por pista."""
    from teclas.model import Line, Song

    song = Song(id="p2", artist="A", title="B")
    song.lines = [Line(english="x", spanish="y")]
    app.store.install_song(song)

    async with app.run_test() as pilot:
        await pilot.press("ctrl+l")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        assert app.screen.__class__.__name__ == "PercentScreen"
        # bajar a 50% y confirmar
        await pilot.press("down")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        assert app.screen.__class__.__name__ == "TrainerScreen"
        assert app.screen.percent == 50
        assert app.store.get_setting("percent:p2") == "50"


async def test_percent_modal_remembers_choice(app):
    """La elección previa se preselecciona."""
    from textual.widgets import ListView

    from teclas.model import Line, Song

    song = Song(id="p3", artist="A", title="B")
    song.lines = [Line(english="x", spanish="y")]
    app.store.install_song(song)
    app.store.set_setting("percent:p3", "75")

    async with app.run_test() as pilot:
        await pilot.press("ctrl+l")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        view = app.screen.query_one("#percent-list", ListView)
        assert [10, 25, 50, 75, 100][view.index] == 75


async def test_extra_char_marks_space_in_target(app):
    """Un carácter extra marca en rojo el espacio esperado en la canción."""
    from textual.widgets import Label

    from teclas.model import Line, Song
    from teclas.screens.trainer import TrainerScreen

    song = Song(id="m1", artist="A", title="B")
    song.lines = [Line(english="I would", spanish="Yo querria")]

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()
        for ch in "Iswould":
            await pilot.press(ch)
        await pilot.pause()
        en = screen.query_one("#line-en", Label).render().plain
        # el espacio entre I y would se muestra como marcador visible
        assert "·" in en
        assert "would" in en


async def test_typed_row_has_border(app):
    """El texto escrito se muestra en un recuadro."""
    from teclas.model import Line, Song
    from teclas.screens.trainer import TrainerScreen

    song = Song(id="b1", artist="A", title="B")
    song.lines = [Line(english="abc", spanish="abc")]

    async with app.run_test() as pilot:
        screen = TrainerScreen(song, app.store, app.http)
        await app.push_screen(screen)
        await pilot.pause()
        typed = screen.query_one("#typed")
        # tiene borde (border-top no es blank)
        assert typed.styles.border_top != ("", "transparent")
