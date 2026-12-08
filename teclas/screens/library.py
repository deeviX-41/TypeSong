"""Pantalla de biblioteca: canciones instaladas."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Input, Label, ListItem, ListView, Static

from ..http import Http
from ..model import Song
from ..store import Store


class LibraryScreen(Screen):
    """Lista de canciones instaladas, con filtro por nombre."""

    BINDINGS = [
        Binding("escape", "back", "Volver"),
        Binding("enter", "play", "Entrenar"),
        Binding("delete", "remove", "Desinstalar"),
    ]

    CSS = """
    LibraryScreen { align: left top; }
    #panel {
        width: 100%;
        max-width: 100;
        height: auto;
        max-height: 90%;
        padding: 1 2;
    }
    #panel-title { color: $accent; text-style: bold; padding: 0 0 1 0; }
    #filter { padding: 0 0 1 0; }
    #songs { height: auto; max-height: 20; border: none; }
    #songs > ListItem { padding: 0 1; }
    #songs > ListItem.--highlight { background: $accent 20%; }
    #detail { color: $text-muted; padding: 1 0 0 0; border-top: solid $panel; }
    """

    def __init__(self, store: Store, http: Http) -> None:
        super().__init__()
        self.store = store
        self.http = http
        self.songs: list[Song] = []
        self.filter_text = ""

    def compose(self) -> ComposeResult:
        with Vertical(id="panel"):
            yield Label("Biblioteca", id="panel-title")
            yield Input(placeholder="Filtrar…", id="filter")
            yield ListView(id="songs")
            yield Static("", id="detail")

    def on_mount(self) -> None:
        self._load()
        self.query_one("#filter", Input).focus()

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
        for song in self.songs:
            best = self.store.best_record(song.id)
            record = f"   [dim]mejor {best.wpm:.0f} ppm[/dim]" if best else ""
            view.append(ListItem(Label(f"{song.display}{record}")))
        if self.songs:
            view.index = 0
            self._update_detail()

    def on_input_changed(self, event: Input.Changed) -> None:
        self.filter_text = event.value
        self._load()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """El Input se come el Enter, así que lo conectamos a la acción de la pantalla."""
        self.action_play()

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        self._update_detail()

    def _update_detail(self) -> None:
        view = self.query_one("#songs", ListView)
        if not view.children or view.index is None:
            self.query_one("#detail", Static).update("")
            return
        song = self.songs[view.index]
        self.query_one("#detail", Static).update(
            f"{song.album or '—'} · {song.genre or '—'} · {song.duration_mm_ss()} · "
            f"{song.total_lines} líneas ({song.translated_count} traducidas)"
        )

    def action_play(self) -> None:
        view = self.query_one("#songs", ListView)
        if not view.children or view.index is None:
            return
        song = self.songs[view.index]
        from .trainer import TrainerScreen

        self.app.push_screen(TrainerScreen(song, self.store, self.http))

    def action_remove(self) -> None:
        view = self.query_one("#songs", ListView)
        if not view.children or view.index is None:
            return
        song = self.songs[view.index]
        self.store.remove_song(song.id)
        self._load()

    def action_back(self) -> None:
        self.dismiss()
