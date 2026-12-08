"""Pantalla de biblioteca: canciones instaladas.

El foco arranca en la lista, que es lo que se usa. El filtro está a la vista
pero atenuado, con una `/` para que se note que hay que pulsarla para escribir.
"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Input, Label, ListItem, ListView, Static

from ..http import Http
from ..model import Song
from ..store import Store
from ..widgets import ConfirmScreen, KeyBar, selection_marker

KEYS = [
    ("↑↓", "elegir"),
    ("Enter", "abrir"),
    ("d", "borrar"),
    ("/", "filtrar"),
    ("Esc", "volver"),
]

KEYS_FILTER = [
    ("↑↓", "elegir"),
    ("Enter", "abrir"),
    ("Esc", "cerrar filtro"),
]


class LibraryScreen(Screen):
    """Lista de canciones instaladas, con filtro por nombre."""

    BINDINGS = [
        # `enter` con prioridad: el ListView se lo come si no.
        Binding("enter", "play", "Abrir", priority=True),
        Binding("d", "remove", "Borrar"),
        Binding("delete", "remove", "Borrar", show=False),
        Binding("slash", "focus_filter", "Filtrar"),
        Binding("escape", "back", "Volver"),
    ]

    CSS = """
    LibraryScreen { }
    #panel {
        width: 100%;
        height: 1fr;
        padding: 1 2 0 2;
    }
    #panel-title { color: $accent; text-style: bold; padding-bottom: 1; }

    /* El filtro se ve, pero atenuado: hay que pulsar / para escribir.
       Ojo: el margen va fuera, no como padding, porque el Input ya tiene
       altura fija y un padding le dejaría 0 filas de contenido. */
    #filter {
        margin-bottom: 1;
        text-opacity: 45%;
    }
    #filter:focus {
        text-opacity: 100%;
    }

    #songs { height: auto; max-height: 20; border: none; }
    #songs > ListItem { padding: 0 1; }
    #songs > ListItem.--highlight { background: $accent 20%; }
    #detail {
        color: $text-muted;
        padding-top: 1;
        border-top: solid $panel;
    }
    #empty { color: $text-muted; padding: 1 0; }
    #bottom { dock: bottom; height: auto; }
    """

    def __init__(self, store: Store, http: Http) -> None:
        super().__init__()
        self.store = store
        self.http = http
        self.songs: list[Song] = []
        self.filter_text = ""
        self._labels: list[Label] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="panel"):
            yield Label("Biblioteca", id="panel-title")
            yield Input(placeholder="/ para filtrar…", id="filter")
            yield ListView(id="songs")
            yield Static("", id="detail")
        with Vertical(id="bottom"):
            yield KeyBar(KEYS)

    def on_mount(self) -> None:
        self._load()
        self.query_one("#songs", ListView).focus()

    # ----------------------------------------------------------------- lista

    def _load(self) -> None:
        all_songs = self.store.list_songs()
        needle = self.filter_text.strip().lower()
        if needle:
            all_songs = [
                s for s in all_songs if needle in s.display.lower() or needle in s.album.lower()
            ]
        self.songs = all_songs

        view = self.query_one("#songs", ListView)
        view.clear()
        self._labels = []
        for _song in self.songs:
            label = Label("")
            self._labels.append(label)
            view.append(ListItem(label))
        if self.songs:
            view.index = 0
        self._refresh_labels()
        self._update_detail()

    def _refresh_labels(self) -> None:
        """Marca con ▸ la canción seleccionada."""
        view = self.query_one("#songs", ListView)
        index = view.index
        for i, (label, song) in enumerate(zip(self._labels, self.songs, strict=False)):
            marker = selection_marker(i == index)
            best = self.store.best_record(song.id)
            record = f"   [dim]mejor {best.wpm:.0f} ppm[/dim]" if best else ""
            label.update(f"{marker}{song.display}{record}")

    def _update_detail(self) -> None:
        song = self._selected()
        if song is None:
            if not self.store.list_songs():
                self.query_one("#detail", Static).update(
                    "No hay pistas instaladas. Pulsa Esc y luego Ctrl+S para buscar."
                )
            else:
                self.query_one("#detail", Static).update("Sin coincidencias con el filtro.")
            return
        self.query_one("#detail", Static).update(
            f"{song.album or '—'} · {song.genre or '—'} · {song.duration_mm_ss()} · "
            f"{song.total_lines} líneas ({song.translated_count} traducidas)"
        )

    def _selected(self) -> Song | None:
        """Canción seleccionada en la lista."""
        try:
            view = self.query_one("#songs", ListView)
        except Exception:  # noqa: BLE001 - pantalla desmontada
            return None
        if not view.children or view.index is None:
            return None
        if view.index >= len(self.songs):
            return None
        return self.songs[view.index]

    def on_input_changed(self, event: Input.Changed) -> None:
        self.filter_text = event.value
        self._load()

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        self._refresh_labels()
        self._update_detail()

    def action_move(self, delta: int) -> None:
        view = self.query_one("#songs", ListView)
        if not view.children:
            return
        current = view.index if view.index is not None else 0
        view.index = max(0, min(len(view.children) - 1, current + delta))
        self._refresh_labels()
        self._update_detail()

    # ----------------------------------------------------------------- filtro

    def action_focus_filter(self) -> None:
        """Pone el foco en el filtro para escribir."""
        self.query_one("#filter", Input).focus()
        self.query_one("#keybar").set_keys(KEYS_FILTER)

    def _focus_list(self) -> None:
        self.query_one("#songs", ListView).focus()
        self.query_one("#keybar").set_keys(KEYS)

    # --------------------------------------------------------------- acciones

    def action_play(self) -> None:
        song = self._selected()
        if song is None:
            return
        from ..widgets import PercentScreen
        from .trainer import TrainerScreen

        default = int(self.store.get_setting(f"percent:{song.id}", "25") or "25")

        def chosen(percent: int | None) -> None:
            if percent is None:
                return
            # Guardamos la elección para esta pista.
            self.store.set_setting(f"percent:{song.id}", str(percent))
            self.app.push_screen(TrainerScreen(song, self.store, self.http, percent=percent))

        self.app.push_screen(PercentScreen(song.display, default_percent=default), chosen)

    def action_remove(self) -> None:
        """Borra la canción seleccionada, previa confirmación."""
        song = self._selected()
        if song is None:
            return

        def done(confirmed: bool | None) -> None:
            if confirmed:
                self.store.remove_song(song.id)
                self._load()

        self.app.push_screen(
            ConfirmScreen(
                "¿Borrar esta pista?",
                f"{song.display}\nSe borran también sus marcas de velocidad.",
            ),
            done,
        )

    def action_back(self) -> None:
        """Esc: cierra el filtro si está abierto; si no, sale."""
        if self.focused is self.query_one("#filter", Input):
            self._focus_list()
            return
        self.dismiss()
