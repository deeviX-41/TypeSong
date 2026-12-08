"""Pantalla de búsqueda e instalación de canciones."""

from __future__ import annotations

import asyncio

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Input, Label, ListItem, ListView, Static

from ..http import Http
from ..model import SearchResult
from ..search import search
from ..store import Store

RESULT_LIMIT = 12


class SearchScreen(Screen):
    """Búsqueda de canciones con previsualización e instalación."""

    BINDINGS = [
        Binding("escape", "back", "Volver"),
        Binding("enter", "install", "Instalar"),
    ]

    CSS = """
    SearchScreen {
        align: left top;
    }
    #panel {
        width: 100%;
        max-width: 100;
        height: auto;
        max-height: 90%;
        padding: 1 2;
    }
    #panel-title {
        color: $accent;
        text-style: bold;
        padding: 0 0 1 0;
    }
    #status { color: $text-muted; padding: 0 0 1 0; }
    #results { height: auto; max-height: 22; border: none; }
    #results > ListItem { padding: 0 1; }
    #results > ListItem.--highlight { background: $accent 20%; }
    #preview {
        color: $text-muted;
        padding: 1 0 0 0;
        border-top: solid $panel;
    }
    """

    def __init__(self, store: Store, http: Http) -> None:
        super().__init__()
        self.store = store
        self.http = http
        self.results: list[SearchResult] = []
        self._search_task: asyncio.Task | None = None

    def compose(self) -> ComposeResult:
        with Vertical(id="panel"):
            yield Label("Buscar canción", id="panel-title")
            yield Input(placeholder="Escribe artista o título…  (p. ej. teenagers)", id="query")
            yield Static("", id="status")
            yield ListView(id="results")
            yield Static("", id="preview")

    def on_mount(self) -> None:
        self.query_one("#query", Input).focus()

    # ------------------------------------------------------------- búsqueda

    def on_input_changed(self, event: Input.Changed) -> None:
        """Busca mientras se escribe, con un pequeño retardo."""
        if self._search_task:
            self._search_task.cancel()
        term = event.value.strip()
        if len(term) < 2:
            self.results = []
            self._render_results()
            self.query_one("#status", Static).update("")
            return
        self._search_task = asyncio.create_task(self._do_search(term))

    async def _do_search(self, term: str) -> None:
        try:
            await asyncio.sleep(0.35)  # evita buscar en cada tecla
            results = await asyncio.to_thread(search, self.http, term)
        except asyncio.CancelledError:
            return
        except Exception as exc:  # noqa: BLE001
            self.query_one("#status", Static).update(f"Error buscando: {exc}")
            return
        self.results = results[:RESULT_LIMIT]
        self.query_one("#status", Static).update(
            f"{len(self.results)} resultado{'s' if len(self.results) != 1 else ''}"
            if self.results
            else "Sin resultados"
        )
        self._render_results()

    def _render_results(self) -> None:

        view = self.query_one("#results", ListView)
        view.clear()
        for res in self.results:
            label = Label(
                f"{res.artist} — {res.title}"
                + (f"   [dim]{res.genre}[/dim]" if res.genre else "")
                + (f"   [dim]{res.duration // 60}:{res.duration % 60:02d}[/dim]" if res.duration else "")
            )
            view.append(ListItem(label))
        if self.results:
            view.index = 0
            self._update_preview()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """El Input se come el Enter, así que lo conectamos a la acción de la pantalla."""
        self.action_install()

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        self._update_preview()

    def _update_preview(self) -> None:
        view = self.query_one("#results", ListView)
        if not view.children or view.index is None:
            self.query_one("#preview", Static).update("")
            return
        res = self.results[view.index]
        installed = self.store.is_installed(res.lrclib_id) if res.lrclib_id else False
        mark = "  [green]✓ instalada[/green]" if installed else ""
        self.query_one("#preview", Static).update(
            f"{res.album or '—'} · {res.duration // 60}:{res.duration % 60:02d}{mark}"
            if res.duration or res.album
            else ""
        )

    # ------------------------------------------------------------ instalación

    def action_install(self) -> None:
        """Instala la canción seleccionada: descarga letra y traduce."""
        view = self.query_one("#results", ListView)
        if not view.children or view.index is None:
            return
        res = self.results[view.index]
        self.query_one("#status", Static).update(f"Descargando {res.display}…")
        self.run_worker(self._install(res), exclusive=True)

    async def _install(self, res: SearchResult) -> None:
        from ..lyrics import fetch_song
        from ..translate import translate_song

        try:
            song = await asyncio.to_thread(
                fetch_song, self.http, res.artist, res.title, res.lrclib_id
            )
        except Exception as exc:  # noqa: BLE001
            self.query_one("#status", Static).update(f"Error descargando: {exc}")
            return

        if song is None:
            self.query_one("#status", Static).update(
                f"[red]No se encontró la letra de {res.display}[/red]"
            )
            return

        if not res.album:
            song.album = res.album
        if not res.genre:
            song.genre = res.genre
        if not song.duration:
            song.duration = res.duration

        # Traducimos y guardamos en caché, así la próxima vez es instantáneo.
        self.query_one("#status", Static).update(f"Traduciendo {song.display}…")
        try:
            texts = await asyncio.to_thread(
                translate_song, self.http, [ln.english for ln in song.lines], "google", self.store
            )
        except Exception as exc:  # noqa: BLE001
            self.query_one("#status", Static).update(f"Error traduciendo: {exc}")
            texts = [""] * len(song.lines)

        for line, text in zip(song.lines, texts, strict=False):
            line.spanish = text

        await asyncio.to_thread(self.store.install_song, song)
        self.query_one("#status", Static).update(
            f"[green]✓ {song.display} instalada[/green] "
            f"({song.translated_count}/{song.total_lines} líneas traducidas)"
        )

    def action_back(self) -> None:
        self.dismiss()
