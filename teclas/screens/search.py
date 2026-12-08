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
        self._installing = False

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
        """Instala la canción seleccionada: descarga letra y traduce.

        Si la búsqueda aún no ha terminado, se espera a que termine en vez de
        ignorar el Enter en silencio (que es lo que hacia antes).
        """
        if self._installing:
            return  # ya hay una instalación en curso

        if not self.results:
            task = self._search_task
            if task is not None and not task.done():
                self.query_one("#status", Static).update("Buscando…")
                self.run_worker(self._install_when_ready())
            else:
                self.query_one("#status", Static).update(
                    "No hay resultados que instalar"
                )
            return

        self._start_install(self._selected())

    def _selected(self) -> SearchResult | None:
        """Resultado seleccionado en la lista.

        Devuelve ``None`` si la pantalla ya no está montada: un worker puede
        seguir vivo después de que el usuario haya salido de la pantalla.
        """
        try:
            view = self.query_one("#results", ListView)
        except Exception:  # noqa: BLE001 - pantalla desmontada
            return None
        if not view.children or view.index is None:
            return None
        if view.index >= len(self.results):
            return None
        return self.results[view.index]

    async def _install_when_ready(self) -> None:
        """Espera a que termine la búsqueda y entonces instala."""
        task = self._search_task
        if task is not None:
            try:
                await task
            except Exception:  # noqa: BLE001 - la búsqueda ya informa de sus errores
                pass
        if self._installing:
            return
        res = self._selected()
        if res is None:
            self._set_status("No hay resultados que instalar")
            return
        self._start_install(res)

    def _start_install(self, res: SearchResult | None) -> None:
        """Arranca la instalación de una canción."""
        if res is None:
            self._set_status("No hay resultados que instalar")
            return
        self._installing = True
        self._set_status(f"Descargando {res.display}…")
        self.run_worker(self._install(res))

    async def _install(self, res: SearchResult) -> None:
        from ..lyrics import fetch_song
        from ..translate import translate_song

        try:
            try:
                song = await asyncio.to_thread(
                    fetch_song, self.http, res.artist, res.title, res.lrclib_id
                )
            except Exception as exc:  # noqa: BLE001
                self._set_status(f"[red]Error descargando: {exc}[/red]")
                return

            if song is None:
                self._set_status(f"[red]No se encontró la letra de {res.display}[/red]")
                return

            # Los metadatos de iTunes complementan los de lrclib.
            if res.album:
                song.album = res.album
            if res.genre:
                song.genre = res.genre
            if not song.duration and res.duration:
                song.duration = res.duration

            # Traducimos y guardamos en caché, así la próxima vez es instantáneo.
            self._set_status(f"Traduciendo {song.display}…")

            def on_progress(done: int, total: int) -> None:
                # Se llama desde el hilo del worker: hay que saltar al de la UI.
                self.app.call_from_thread(
                    self._set_status,
                    f"Traduciendo {song.display}…  {done}/{total}",
                )

            try:
                texts = await asyncio.to_thread(
                    translate_song,
                    self.http,
                    [ln.english for ln in song.lines],
                    "google",
                    self.store,
                    on_progress,
                )
            except Exception as exc:  # noqa: BLE001
                self._set_status(f"[red]Error traduciendo: {exc}[/red]")
                texts = [""] * len(song.lines)

            for line, text in zip(song.lines, texts, strict=False):
                line.spanish = text

            await asyncio.to_thread(self.store.install_song, song)
            self._set_status(
                f"[green]✓ {song.display} instalada[/green] "
                f"({song.translated_count}/{song.total_lines} líneas traducidas)"
            )
        finally:
            self._installing = False

    def _set_status(self, text: str) -> None:
        """Actualiza la línea de estado (si la pantalla sigue montada)."""
        try:
            self.query_one("#status", Static).update(text)
        except Exception:  # noqa: BLE001 - la pantalla puede haberse cerrado
            pass

    def action_back(self) -> None:
        """Vuelve atrás, salvo que haya una instalación en curso."""
        if self._installing:
            self._set_status(
                "[yellow]Instalando… espera a que termine para salir[/yellow]"
            )
            return
        self.dismiss()
