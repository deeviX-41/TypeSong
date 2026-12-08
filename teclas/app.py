"""La aplicación Textual de TypeSong.

Es una TUI en el estilo de opencode: una pantalla principal con la letra, y
una paleta de comandos (``Ctrl+P``) para buscar, instalar y entrenar.
"""

from __future__ import annotations

from pathlib import Path

from textual.app import App
from textual.binding import Binding
from textual.command import Hit, Hits, Provider
from textual.containers import Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Input, Label

from .http import Http
from .screens.library import LibraryScreen
from .screens.search import SearchScreen
from .store import Store
from .widgets import KeyBar

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class CommandPaletteProvider(Provider):
    """Comandos extra de la paleta integrada de Textual (``Ctrl+P``)."""

    async def search(self, query: str) -> Hits:
        matcher = self.matcher(query)
        for name, help_text, callback in (
            ("Buscar canción", "Busca e instala una canción nueva", self.app.action_search),
            ("Biblioteca", "Canciones ya instaladas", self.app.action_library),
        ):
            score = matcher.match(name)
            if score > 0:
                yield Hit(
                    score,
                    matcher.highlight(name),
                    callback,
                    help=help_text,
                )


class PaletteScreen(ModalScreen[None]):
    """Paleta de comandos propia, al estilo de opencode."""

    BINDINGS = [Binding("escape", "dismiss", "Cerrar", show=False)]

    CSS = """
    PaletteScreen {
        align: left top;
    }
    #palette {
        width: 70;
        height: auto;
        max-height: 70%;
        background: $panel;
        border: round $accent;
        padding: 0 1;
    }
    #palette-title {
        color: $accent;
        text-style: bold;
        padding: 0 0 1 0;
    }
    #palette Input {
        border: none;
        padding: 0;
        background: $panel;
    }
    #palette-hint {
        color: $text-muted;
        padding: 0 0 1 0;
    }
    """

    def __init__(self, commands: list[tuple[str, str, object]]) -> None:
        super().__init__()
        self.commands = commands

    def compose(self):
        with Vertical(id="palette"):
            yield Label("TypeSong", id="palette-title")
            yield Input(placeholder="Buscar canción o comando…", id="palette-input")
            yield Label("↑↓ elegir · Enter ejecutar · Esc cerrar", id="palette-hint")

    def on_mount(self) -> None:
        self.query_one("#palette-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._run(event.value)

    def on_key(self, event) -> None:
        """Permite elegir con ↑↓ y ejecutar con Enter."""
        if event.key in ("up", "down"):
            index = self._index
            direction = -1 if event.key == "up" else 1
            self._index = max(0, min(len(self.commands) - 1, index + direction))
            self._render_commands()
            event.stop()

    _index = 0

    def _render_commands(self) -> None:
        from textual.widgets import ListItem

        container = self.query_one("#palette-commands", Vertical)
        container.remove_children()
        for idx, (name, _help, _cb) in enumerate(self.commands):
            style = "reverse" if idx == self._index else ""
            container.mount(ListItem(Label(f" {name} "), classes=style))

    def _run(self, value: str) -> None:
        query = value.strip().lower()
        if not query:
            self.dismiss()
            return
        for name, _help, callback in self.commands:
            if query in name.lower():
                self.dismiss()
                self.app.call_later(callback)
                return
        self.dismiss()


class TypeSongApp(App):
    """Aplicación principal."""

    TITLE = "TypeSong"
    SUB_TITLE = "type trainer de canciones en inglés"

    CSS = """
    Screen { background: $surface; }
    #body { padding: 1 2; }
    """

    BINDINGS = [
        Binding("ctrl+p", "command_palette", "Paleta", show=False),
        Binding("ctrl+g", "palette", "Paleta"),
        Binding("ctrl+s", "search", "Buscar"),
        Binding("ctrl+l", "library", "Biblioteca"),
        Binding("ctrl+q", "quit", "Salir"),
        Binding("f1", "help", "Ayuda"),
    ]

    COMMANDS = {CommandPaletteProvider}

    def __init__(self, store: Store | None = None, http: Http | None = None) -> None:
        super().__init__()
        self.store = store or Store()
        self.http = http or Http()
        self._palette_commands: list[tuple[str, str, object]] = []

    def on_mount(self) -> None:
        self._palette_commands = [
            ("Buscar canción", "Busca e instala una canción nueva", self.action_search),
            ("Biblioteca", "Canciones ya instaladas", self.action_library),
        ]
        self.push_screen(HomeScreen())

    # ------------------------------------------------------------- acciones

    def action_search(self) -> None:
        self.push_screen(SearchScreen(self.store, self.http))

    def action_library(self) -> None:
        self.push_screen(LibraryScreen(self.store, self.http))

    def action_palette(self) -> None:
        self.push_screen(PaletteScreen(self._palette_commands))

    def action_help(self) -> None:
        self.notify("TypeSong · Ctrl+P paleta · Ctrl+S buscar · Ctrl+L biblioteca", 5)

    async def run_callback(self, callback, path=None) -> None:
        callback()

    # ------------------------------------------------------------- comando CLI

    def action_quit(self) -> None:  # type: ignore[override]
        self.store.close()
        self.http.close()
        self.exit()


class HomeScreen(Screen):
    """Pantalla inicial: resumen de la biblioteca."""

    CSS = """
    HomeScreen { align: left top; }
    #home {
        width: 100%;
        max-width: 100;
        height: auto;
        padding: 2 3;
    }
    #home-title {
        color: $accent;
        text-style: bold;
        padding: 0 0 0 0;
    }
    #home-sub {
        color: $text-muted;
        padding: 0 0 2 0;
    }
    #home-body { color: $text; }
    #home-bottom { dock: bottom; height: auto; }
    """

    def compose(self):
        with Vertical(id="home"):
            yield Label("TypeSong", id="home-title")
            yield Label("Type trainer de canciones en inglés", id="home-sub")
            yield Label("", id="home-body")
        with Vertical(id="home-bottom"):
            yield KeyBar(
                [
                    ("Ctrl+S", "buscar"),
                    ("Ctrl+L", "biblioteca"),
                    ("Ctrl+P", "paleta"),
                    ("Ctrl+Q", "salir"),
                ],
                id="home-keybar",
            )

    def on_mount(self) -> None:
        self.refresh_body()

    def refresh_body(self) -> None:
        app = self.app
        store = getattr(app, "store", None)
        if store is None:
            return
        songs = store.list_songs()
        stats = store.stats()
        if not songs:
            body = (
                "No hay canciones instaladas.\n\n"
                "Pulsa  Ctrl+S  para buscar una canción,\n"
                "o     Ctrl+P  para la paleta de comandos."
            )
        else:
            body = (
                f"{len(songs)} canción{'s' if len(songs) != 1 else ''} instalada"
                f"{'s' if len(songs) != 1 else ''}  ·  {stats['sessions']} sesión"
                f"{'es' if stats['sessions'] != 1 else ''}  ·  mejor {stats['best_wpm']:.0f} ppm\n\n"
                "Ctrl+L  biblioteca    Ctrl+S  buscar    Ctrl+P  paleta"
            )
        self.query_one("#home-body", Label).update(body)
