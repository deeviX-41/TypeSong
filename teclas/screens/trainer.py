"""Pantalla de entrenamiento: escribes la línea en inglés, ves la traducción.

Disposición:

    I found a love, for me                     ← línea inglesa (la que escribes)
    He encontrado un amor, para mí             ← traducción (atenuada)

    H e   e n c o n t r a d o   _ a m o r ...   ← lo que llevas escrito
    ▓▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░   ← progreso

La verdad siempre es la línea en inglés. El resaltado palabra a palabra de la
traducción es una pista visual best-effort (ver ``align.py``).
"""

from __future__ import annotations

import asyncio

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Label, Static

from ..http import Http
from ..model import Song
from ..stats import TypingStats
from ..store import Store

CORRECT = "green"
WRONG = "red"
PENDING = "grey"


class TrainerScreen(Screen):
    """Entrenamiento de velocidad sobre una canción."""

    BINDINGS = [
        Binding("escape", "quit_trainer", "Salir"),
        Binding("ctrl+q", "quit_trainer", "Salir"),
        Binding("tab", "skip", "Saltar línea"),
        Binding("ctrl+r", "restart", "Reiniciar"),
        Binding("f1", "toggle_help", "Ayuda"),
    ]

    CSS = """
    TrainerScreen { align: left top; }
    #trainer {
        width: 100%;
        max-width: 100;
        height: auto;
        padding: 1 2;
    }
    #song-title { color: $accent; text-style: bold; }
    #progress-label { color: $text-muted; padding: 0 0 1 0; }
    #line-en {
        text-style: bold;
        padding: 0 0 1 0;
    }
    #line-es { color: $text-muted; padding: 0 0 1 0; }
    #typed { padding: 0 0 1 0; }
    #metrics { color: $text-muted; }
    #help { color: $text-muted; padding: 1 0 0 0; }
    """

    def __init__(self, song: Song, store: Store, http: Http) -> None:
        super().__init__()
        self.song = song
        self.store = store
        self.http = http
        self.index = 0
        self.typed = ""
        self.stats = TypingStats()
        self.show_help = False
        self._pairing: list[tuple[str, str | None]] = []
        # Token que identifica la línea para la que se pidió el emparejamiento.
        self._pairing_token = 0

    def compose(self) -> ComposeResult:
        with Vertical(id="trainer"):
            yield Label(self.song.display, id="song-title")
            yield Label("", id="progress-label")
            yield Label("", id="line-en")
            yield Label("", id="line-es")
            yield Label("", id="typed")
            yield Label("", id="metrics")
            yield Label("", id="help")
        yield Static("", id="dummy")

    def on_mount(self) -> None:
        self._redraw()
        self._prepare_pairing()

    # ------------------------------------------------------------- renderizado

    def _current_line(self):
        """Línea actual (si queda alguna por escribir)."""
        if self.index < len(self.song.lines):
            return self.song.lines[self.index]
        return None

    def _redraw(self) -> None:
        line = self._current_line()
        total = self.song.total_lines

        if line is None:
            self.query_one("#progress-label", Label).update("Canción completada")
            self.query_one("#line-en", Label).update("[green]✓ Letra completa[/green]")
            self.query_one("#line-es", Label).update("")
            self.query_one("#typed", Label).update("")
            self.query_one("#metrics", Label).update(self.stats.summary())
            return

        self.query_one("#progress-label", Label).update(
            f"Línea {self.index + 1} / {total}   ·   {self.song.artist} — {self.song.title}"
        )
        self.query_one("#line-en", Label).update(self._highlight_target(line.english))
        self.query_one("#line-es", Label).update(self._highlight_translation(line))
        self.query_one("#typed", Label).update(self._render_typed(line.english))
        self.query_one("#metrics", Label).update(self.stats.summary())

    def _highlight_target(self, text: str) -> str:
        """Colorea la línea objetivo: lo escrito bien, mal y lo que falta."""
        out: list[str] = []
        for i, ch in enumerate(text):
            if i < len(self.typed):
                out.append(f"[{CORRECT if self.typed[i] == ch else WRONG}]{ch}[/]")
            elif ch == " ":
                out.append(" ")
            else:
                out.append(f"[{PENDING}]{ch}[/]")
        return "".join(out)

    def _render_typed(self, target: str) -> None:
        """Muestra lo que el usuario ha escrito, con espacios visibles."""
        if not self.typed:
            return "[dim]▏[/dim]" * 1 + " " * max(0, len(target) - 1)
        out = []
        for i, ch in enumerate(self.typed):
            if i < len(target) and ch == target[i]:
                out.append(f"[{CORRECT}]{ch}[/]" if ch != " " else "[green]·[/]")
            else:
                out.append(f"[{WRONG}]{ch}[/]" if ch != " " else "[red]·[/]")
        return "".join(out)

    def _highlight_translation(self, line) -> str:
        """Resalta la palabra española que corresponde a la palabra en curso.

        Emparejamiento best-effort; si no hay datos, la línea se muestra tal cual.
        """
        if not line.spanish:
            return "[dim](sin traducción)[/dim]"

        if not self._pairing or not self.typed.strip():
            return line.spanish

        # Palabra inglesa en curso: cuantas palabras completas hay ya.
        # "They're go" -> 1 palabra terminada, la 2ª está en curso (índice 1).
        words_typed = self.typed.rstrip().split(" ")
        word_index = len(words_typed) - 1

        target_es = None
        if 0 <= word_index < len(self._pairing):
            target_es = self._pairing[word_index][1]

        if not target_es:
            return line.spanish

        # Resaltamos la primera aparición del término español.
        idx = line.spanish.lower().find(target_es.lower())
        if idx < 0:
            return line.spanish
        return (
            line.spanish[:idx]
            + f"[{CORRECT}]{line.spanish[idx: idx + len(target_es)]}[/]"
            + line.spanish[idx + len(target_es) :]
        )

    # ---------------------------------------------------------------- entrada

    def on_key(self, event) -> None:
        """Captura la pulsación y la compara con la línea objetivo."""
        line = self._current_line()
        if line is None:
            return

        if event.key == "tab":
            return  # lo gestiona el binding

        if event.key == "backspace":
            if self.typed:
                self.typed = self.typed[:-1]
                self._redraw()
            event.stop()
            return

        # Textual nombra las teclas ("apostrophe", "minus"...) pero `character`
        # trae el carácter real. Las letras ya llegan como carácter único.
        key = event.character or ""
        if not key or len(key) != 1:
            return  # teclas de control o caracteres múltiples

        expected = line.english[len(self.typed) : len(self.typed) + 1]
        self.typed += key
        self.stats.key(correct=(key == expected))

        if self.typed == line.english:
            self.stats.finish_line()
            self.index += 1
            self.typed = ""
            self._prepare_pairing()
        self._redraw()
        event.stop()

    def _prepare_pairing(self) -> None:
        """Prepara el emparejamiento de palabras de la línea actual.

        El emparejamiento necesita candidatos de traducción (llamadas de red), así
        que va en un worker: el teclado nunca debe esperar por él.
        """
        self._pairing = []
        line = self._current_line()
        if line is None or not line.spanish:
            return

        self._pairing_token += 1
        self._pairing_task(line, self._pairing_token)

    @work(exclusive=False, group="pairing")
    async def _pairing_task(self, line, token: int) -> None:
        """Calcula el emparejamiento de palabras en segundo plano."""
        from ..align import WordAligner

        try:
            aligner = WordAligner(self.http, self.store)
            pairs = await asyncio.to_thread(aligner.align, line.english, line.spanish)
        except Exception:  # noqa: BLE001 - es decorativo, nunca debe romper el trainer
            pairs = []

        # Descartamos el resultado si el usuario ya cambió de línea.
        if token == self._pairing_token:
            self._pairing = pairs
            self._redraw()

    # ---------------------------------------------------------------- acciones

    def action_skip(self) -> None:
        line = self._current_line()
        if line is None:
            return
        self.index += 1
        self.typed = ""
        self._prepare_pairing()
        self._redraw()

    def action_restart(self) -> None:
        self.index = 0
        self.typed = ""
        self.stats = TypingStats()
        self._prepare_pairing()
        self._redraw()

    def action_toggle_help(self) -> None:
        self.show_help = not self.show_help
        self.query_one("#help", Label).update(
            "Tab saltar · Ctrl+R reiniciar · Esc salir" if self.show_help else ""
        )

    def action_quit_trainer(self) -> None:
        """Guarda la marca y vuelve a la biblioteca."""
        from ..model import Record

        if self.stats.lines_done:
            self.store.add_record(
                Record(
                    song_id=self.song.id,
                    wpm=self.stats.wpm,
                    accuracy=self.stats.accuracy,
                    errors=self.stats.errors,
                    lines_done=self.stats.lines_done,
                )
            )
        self.dismiss()
