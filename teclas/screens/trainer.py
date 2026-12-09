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
from textual.containers import Center, Vertical
from textual.screen import Screen
from textual.widgets import Label

from ..http import Http
from ..model import Song
from ..stats import TypingStats
from ..store import Store
from ..widgets import KeyBar

KEYS = [
    ("Tab", "saltar"),
    ("Ctrl+R", "reiniciar"),
    ("F2", "ritmo"),
    ("Esc", "salir"),
]

CORRECT = "green"
WRONG = "red"
PENDING = "grey"

def _esc(text: str) -> str:
    """Escapa corchetes para que no se interpreten como markup de Textual."""
    return text.replace("[", r"\[")


# La traduccion va apagada a proposito: no debe competir con la linea inglesa.
# El progreso se pinta en amarillo apagado, no en verde, para que no resalte.
ES_DONE = "#8f7722"      # palabras ya escritas
ES_CURRENT = "#C9A227"   # palabra en curso


class TrainerScreen(Screen):
    """Entrenamiento de velocidad sobre una canción."""

    BINDINGS = [
        Binding("escape", "quit_trainer", "Salir"),
        Binding("ctrl+q", "quit_trainer", "Salir"),
        Binding("tab", "skip", "Saltar línea"),
        Binding("ctrl+r", "restart", "Reiniciar"),
        Binding("f2", "toggle_rhythm", "Ritmo"),
    ]

    CSS = """
    TrainerScreen { }
    #top {
        dock: top;
        height: auto;
        padding: 1 2 0 2;
    }
    #song-title { color: $accent; text-style: bold; }
    #progress-label { color: $text-muted; }

    /* El texto de la cancion, centrado: es lo unico que debe verse. */
    #center {
        height: 1fr;
        align: center middle;
        padding: 0 4;
    }
    #line-en {
        width: 100%;
        text-align: center;
        text-style: bold;
    }
    #line-es {
        width: 100%;
        text-align: center;
        color: $text-muted;
        text-opacity: 60%;
        padding-top: 1;
    }
    #typed {
        width: auto;
        min-width: 20;
        max-width: 100%;
        text-align: center;
        padding: 0 2;
        border: round $accent;
        background: $panel;
        margin-top: 1;
    }

    /* Un unico bloque inferior: metricas y barra de teclas. Dos widgets
       anclados abajo se solapan en la misma fila. */
    #bottom {
        dock: bottom;
        height: auto;
        padding: 0 2;
    }
    #metrics { color: $text-muted; }
    #rhythm { color: $text-muted; }
    """

    def __init__(self, song: Song, store: Store, http: Http, percent: int = 100) -> None:
        super().__init__()
        self.song = song
        self.store = store
        self.http = http
        self.index = 0
        self.typed = ""
        self.stats = TypingStats()
        self._pairing: list[tuple[str, str | None]] = []
        # Token que identifica la línea para la que se pidió el emparejamiento.
        self._pairing_token = 0
        # Modo ritmo: sigue la canción con las marcas de tiempo de lrclib.
        self.rhythm = False
        self._rhythm_timer: object | None = None
        self._song_started_at: float | None = None
        # Porcentaje de la canción a practicar (por líneas).
        self.percent = max(1, min(100, int(percent)))
        total = len(self.song.lines)
        self.limit = max(1, (total * self.percent + 99) // 100) if total else 0

    def compose(self) -> ComposeResult:
        with Vertical(id="top"):
            yield Label(self.song.display, id="song-title")
            yield Label("", id="progress-label")
        with Vertical(id="center"):
            yield Label("", id="line-en")
            yield Label("", id="line-es")
            with Center():
                yield Label("", id="typed")
        with Vertical(id="bottom"):
            yield Label("", id="metrics")
            yield Label("", id="rhythm")
            yield KeyBar(KEYS)

    def on_mount(self) -> None:
        self._redraw()
        self._prepare_pairing()

    # ------------------------------------------------------------- renderizado

    def _current_line(self):
        """Línea actual (si queda alguna por escribir dentro del límite)."""
        if self.index < self.limit:
            return self.song.lines[self.index]
        return None

    def _redraw(self) -> None:
        line = self._current_line()
        total = self.limit

        if line is None:
            done = "sesión completada" if self.limit < len(self.song.lines) else "letra completa"
            self.query_one("#progress-label", Label).update(
                f"{done} · {self.limit}/{len(self.song.lines)} líneas ({self.percent}%)"
            )
            self.query_one("#line-en", Label).update("[green]✓ Completado[/green]")
            self.query_one("#line-es", Label).update("")
            self.query_one("#typed", Label).update("")
            self.query_one("#metrics", Label).update(self.stats.summary())
            self.query_one("#rhythm", Label).update("")
            return

        self.query_one("#progress-label", Label).update(
            f"Línea {self.index + 1} / {total}   ·   {self.percent}%   ·   {self.song.artist} — {self.song.title}"
        )
        self.query_one("#line-en", Label).update(self._highlight_target(line.english))
        self.query_one("#line-es", Label).update(self._highlight_translation(line))
        self.query_one("#typed", Label).update(self._render_typed(line.english))
        self.query_one("#metrics", Label).update(self.stats.summary())
        self.query_one("#rhythm", Label).update(self._render_rhythm(line))

    def _highlight_target(self, text: str) -> str:
        """Colorea la línea objetivo: lo escrito bien, mal y lo que falta.

        Si el error cae en un espacio, se muestra un marcador visible (·) para
        que no parezca que no pasó nada (p. ej. "Iswould" sobre "I would").
        """
        out: list[str] = []
        for i, ch in enumerate(text):
            shown = _esc(ch)
            if i < len(self.typed):
                if self.typed[i] == ch:
                    out.append(f"[{CORRECT}]{shown}[/]")
                else:
                    # Un espacio erróneo es invisible si no se marca.
                    mark = "·" if ch == " " else shown
                    out.append(f"[{WRONG}]{mark}[/]")
            elif ch == " ":
                out.append(" ")
            else:
                out.append(f"[{PENDING}]{shown}[/]")
        return "".join(out)

    def _render_typed(self, target: str) -> str:
        """Muestra lo que se ha escrito, con los espacios a la vista."""
        if not self.typed:
            return "[dim]▏[/dim]"
        out: list[str] = []
        for i, ch in enumerate(self.typed):
            ok = i < len(target) and ch == target[i]
            if ch == " ":
                out.append(f"[{CORRECT if ok else WRONG}]·[/]")
            else:
                out.append(f"[{CORRECT if ok else WRONG}]{_esc(ch)}[/]")
        return "".join(out)

    def _render_rhythm(self, line) -> str:
        """Barra de ritmo: qué línea está sonando y cuánto queda.

        Solo tiene sentido si la canción trae marcas de tiempo (lrclib).
        """
        if not self.song.synced or not self.song.timed:
            return ""

        if self.song.line_start_ms(line) < 0:
            return ""

        elapsed = self._song_elapsed_ms()

        total = self.song.duration * 1000 or 1
        bar_width = 20
        filled = int(max(0, min(1, elapsed / total)) * bar_width)
        bar = "█" * filled + "░" * (bar_width - filled)

        # Cuánto queda para la siguiente línea.
        upcoming = ""
        future = [t for t in self.song.timed if t.time_ms > elapsed]
        if future:
            gap = (future[0].time_ms - elapsed) / 1000
            if gap < 60:
                upcoming = f"  ·  siguiente en {gap:.0f}s"

        return f"{bar}  {elapsed // 1000}s{upcoming}"

    def _song_elapsed_ms(self) -> int:
        """Milisegundos transcurridos desde que arrancó la canción.

        Usa el reloj real, no el tiempo de tecleo: el objetivo es dar una
        sensacion de ritmo, no un metronomo exacto.
        """
        import time

        if self._song_started_at is None:
            self._song_started_at = time.monotonic()
        return int((time.monotonic() - self._song_started_at) * 1000)

    def _highlight_translation(self, line) -> str:
        """Pinta el progreso en la línea española.

        El emparejamiento da, para cada palabra inglesa, el índice de la
        palabra española que le corresponde. Con eso se pinta de forma
        *acumulada*: lo ya escrito queda en amarillo tenue, la palabra en curso
        en amarillo más vivo, y el resto sin tocar.

        Es una pista visual best-effort; la verdad siempre es la línea inglesa.
        """
        if not line.spanish:
            return "[dim](sin traducción)[/dim]"

        if not self.typed:
            return _esc(line.spanish)

        from ..align import token_spans

        spans = token_spans(line.spanish)
        if not spans or not self._pairing:
            return _esc(line.spanish)

        # Palabra inglesa en curso: cada espacio cierra una palabra.
        current = self.typed.count(" ")

        # Índice español más alto entre las palabras ya completadas.
        done_max = -1
        for i in range(min(current, len(self._pairing))):
            idx = self._pairing[i][1]
            if idx is not None:
                done_max = max(done_max, idx)

        cur_idx = None
        if current < len(self._pairing):
            cur_idx = self._pairing[current][1]

        out: list[str] = []
        last = 0
        for j, (_token, start, end) in enumerate(spans):
            out.append(_esc(line.spanish[last:start]))
            word = _esc(line.spanish[start:end])
            if cur_idx is not None and j == cur_idx:
                out.append(f"[{ES_CURRENT}]{word}[/]")
            elif j <= done_max:
                out.append(f"[{ES_DONE}]{word}[/]")
            else:
                out.append(word)
            last = end
        out.append(_esc(line.spanish[last:]))
        return "".join(out)

    # ---------------------------------------------------------------- entrada

    def on_key(self, event) -> None:
        """Captura la pulsación y la compara con la línea objetivo.

        Un error no bloquea: se marca en rojo y se puede seguir escribiendo.
        """
        line = self._current_line()
        if line is None:
            # Aun terminada, dejamos pasar teclas de control (Esc, Ctrl+R...).
            return

        # Dejamos pasar las teclas de control para que las manejen los bindings
        # (escape, ctrl+r, f2...). Esc llega como character="\x1b" (long. 1),
        # así que no basta con mirar la longitud.
        if event.key in ("tab", "escape"):
            return

        if event.key == "backspace":
            if self.typed:
                self.typed = self.typed[:-1]
                self._redraw()
            event.stop()
            return

        # Cualquier otra tecla no imprimible (ctrl+r, f2, flechas...) se deja
        # pasar para que la gestione el sistema de bindings.
        if event.is_printable is False:
            return

        key = event.character or ""
        if not key or not key.isprintable():
            return

        target = line.english
        if len(self.typed) >= len(target):
            event.stop()
            return

        expected = target[len(self.typed)]
        self.typed += key
        self.stats.key(correct=(key == expected))

        if self.typed == target:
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

    def action_toggle_rhythm(self) -> None:
        """Activa o desactiva la barra de ritmo.

        Solo tiene efecto si la canción trae marcas de tiempo (lrclib).
        """
        if not self.song.timed:
            self.notify("Esta canción no tiene marcas de tiempo para el modo ritmo.", severity="warning")
            self.query_one("#metrics", Label).update(
                "Ritmo no disponible: esta canción no trae marcas de tiempo"
            )
            return
        self.rhythm = not self.rhythm
        if self.rhythm:
            self._start_rhythm_timer()
        else:
            self._stop_rhythm_timer()
        self._redraw()
        state = "ritmo: ON" if self.rhythm else "ritmo: OFF"
        self.query_one("#metrics", Label).update(self.stats.summary() + f"   ·   {state}")
        self.notify(state, severity="information", timeout=1.5)

    def _start_rhythm_timer(self) -> None:
        """Refresca la barra de ritmo dos veces por segundo."""
        self._stop_rhythm_timer()
        if not self.rhythm:
            return
        self.set_interval(0.5, self._tick_rhythm)

    def _stop_rhythm_timer(self) -> None:
        timer = self._rhythm_timer
        if timer is not None:
            try:
                timer.stop()
            except Exception:  # noqa: BLE001
                pass
            self._rhythm_timer = None

    def _tick_rhythm(self) -> None:
        """Actualiza la barra de ritmo mientras está visible."""
        if not self.rhythm:
            return
        line = self._current_line()
        if line is None:
            return
        self.query_one("#rhythm", Label).update(self._render_rhythm(line))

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
