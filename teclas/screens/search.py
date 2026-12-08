"""Pantalla de búsqueda e instalación de canciones.

El foco se queda en el cuadro de texto (que es donde se escribe), pero las
flechas y el Enter mueven y actúan sobre la lista: no hace falta usar Tab para
nada.
"""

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
from ..widgets import KeyBar, selection_marker

RESULT_LIMIT = 12

KEYS = [
    ("↑↓", "elegir"),
    ("Enter", "instalar"),
    ("Esc", "volver"),
]


class SearchScreen(Screen):
    """Búsqueda de canciones con previsualización e instalación."""

    BINDINGS = [
        # Con `priority` estas teclas funcionan aunque el foco esté en el
        # cuadro de texto: se puede escribir y elegir a la vez.
        Binding("up", "move(-1)", "Subir", show=False, priority=True),
        Binding("down", "move(1)", "Bajar", show=False, priority=True),
        Binding("enter", "install", "Instalar", priority=True),
        Binding("escape", "back", "Volver"),
    ]

    CSS = """
    SearchScreen { }
    #panel {
        width: 100%;
        height: 1fr;
        padding: 1 2 0 2;
    }
    #panel-title {
        color: $accent;
        text-style: bold;
        padding-bottom: 1;
    }
    #status { color: $text-muted; padding-bottom: 1; }
    #results { height: auto; max-height: 20; border: none; }
    #results > ListItem { padding: 0 1; }
    #results > ListItem.--highlight { background: $accent 20%; }
    #preview {
        color: $text-muted;
        padding-top: 1;
        border-top: solid $panel;
    }
    #bottom { dock: bottom; height: auto; }
    """

    def __init__(self, store: Store, http: Http) -> None:
        super().__init__()
        self.store = store
        self.http = http
        self.results: list[SearchResult] = []
        self._search_task: asyncio.Task | None = None
        self._installing = False
        self._labels: list[Label] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="panel"):
            yield Label("Buscar canción", id="panel-title")
            yield Input(placeholder="Escribe artista o título…  (p. ej. teenagers)", id="query")
            yield Static("", id="status")
            yield ListView(id="results")
            yield Static("", id="preview")
        with Vertical(id="bottom"):
            yield KeyBar(KEYS)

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
            self._set_status("")
            return
        self._search_task = asyncio.create_task(self._do_search(term))

    async def _do_search(self, term: str) -> None:
        try:
            await asyncio.sleep(0.35)  # evita buscar en cada tecla
            results = await asyncio.to_thread(search, self.http, term)
        except asyncio.CancelledError:
            return
        except Exception as exc:  # noqa: BLE001
            self._set_status(f"[red]Error buscando: {exc}[/red]")
            return
        self.results = results[:RESULT_LIMIT]
        self._set_status(
            f"{len(self.results)} resultado{'s' if len(self.results) != 1 else ''}"
            if self.results
            else "Sin resultados"
        )
        self._render_results()

    def _render_results(self) -> None:
        view = self.query_one("#results", ListView)
        view.clear()
        self._labels = []
        for _res in self.results:
            label = Label("", classes="result")
            self._labels.append(label)
            view.append(ListItem(label))
        if self.results:
            view.index = 0
        self._refresh_labels()
        self._update_preview()

    def _refresh_labels(self) -> None:
        """Marca con ▸ el resultado seleccionado."""
        view = self.query_one("#results", ListView)
        index = view.index
        for i, (label, res) in enumerate(zip(self._labels, self.results, strict=False)):
            marker = selection_marker(i == index)
            extra = f"   [dim]{res.genre}[/dim]" if res.genre else ""
            if res.duration:
                extra += f"   [dim]{res.duration // 60}:{res.duration % 60:02d}[/dim]"
            label.update(f"{marker}{res.artist} — {res.title}{extra}")

    def action_move(self, delta: int) -> None:
        """Mueve la selección de la lista."""
        view = self.query_one("#results", ListView)
        if not view.children:
            return
        current = view.index if view.index is not None else 0
        view.index = max(0, min(len(view.children) - 1, current + delta))
        self._refresh_labels()
        self._update_preview()

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        self._refresh_labels()
        self._update_preview()

    def _update_preview(self) -> None:
        res = self._selected()
        if res is None:
            self.query_one("#preview", Static).update("")
            return
        installed = self.store.is_installed(res.lrclib_id) if res.lrclib_id else False
        mark = "  [green]✓ instalada[/green]" if installed else ""
        parts = [p for p in (res.album, f"{res.duration // 60}:{res.duration % 60:02d}" if res.duration else "") if p]
        self.query_one("#preview", Static).update(
            (" · ".join(parts) + mark) if (parts or mark) else ""
        )

    # ------------------------------------------------------------ instalación

    def _selected(self) -> SearchResult | None:
        """Resultado seleccionado en la lista."""
        try:
            view = self.query_one("#results", ListView)
        except Exception:  # noqa: BLE001 - pantalla desmontada
            return None
        if not view.children or view.index is None:
            return None
        if view.index >= len(self.results):
            return None
        return self.results[view.index]

    def action_install(self) -> None:
        """Instala la canción seleccionada: descarga letra y traduce.

        Si la búsqueda aún no ha terminado, se espera a que termine en vez de
        ignorar el Enter en silencio.
        """
        if self._installing:
            return  # ya hay una instalación en curso

        if not self.results:
            task = self._search_task
            if task is not None and not task.done():
                self._set_status("Buscando…")
                self.run_worker(self._install_when_ready())
            else:
                self._set_status("No hay resultados que instalar")
            return

        self._start_install(self._selected())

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
            self._update_preview()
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
            self._set_status("[yellow]Instalando… espera a que termine para salir[/yellow]")
            return
        self.dismiss()
