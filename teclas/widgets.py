"""Widgets compartidos por las pantallas."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Label, Static


class KeyBar(Static):
    """Barra de teclas de la pantalla actual.

    Va siempre visible, para que no haya que adivinar cómo moverse. Se le pasa
    una lista de pares ``(tecla, descripción)``.
    """

    DEFAULT_CSS = """
    KeyBar {
        height: 1;
        background: $panel;
        color: $text-muted;
        padding: 0 1;
    }
    """

    def __init__(self, keys: list[tuple[str, str]], id: str = "keybar") -> None:
        super().__init__("", id=id)
        self._keys = keys

    def on_mount(self) -> None:
        self.update(self._render_keys())

    def _render_keys(self) -> str:
        parts = [f"[b]{key}[/b] {label}" for key, label in self._keys]
        return "   ·   ".join(parts)

    def set_keys(self, keys: list[tuple[str, str]]) -> None:
        """Cambia las teclas mostradas (p. ej. según el foco)."""
        self._keys = keys
        self.update(self._render_keys())


class ConfirmScreen(ModalScreen[bool]):
    """Confirmación para acciones destructivas.

    Devuelve ``True`` si se confirma y ``False`` si se cancela.
    """

    BINDINGS = [
        Binding("escape", "cancel", "Cancelar"),
        Binding("n", "cancel", "No", show=False),
        Binding("s", "confirm", "Sí", show=False),
        Binding("y", "confirm", "Sí", show=False),
        Binding("enter", "confirm", "Confirmar"),
    ]

    CSS = """
    ConfirmScreen {
        align: center middle;
    }
    #confirm {
        width: 60;
        height: auto;
        background: $panel;
        border: round $warning;
        padding: 1 2;
    }
    #confirm-title {
        color: $warning;
        text-style: bold;
        padding-bottom: 1;
    }
    #confirm-body { padding-bottom: 1; }
    #confirm-hint { color: $text-muted; }
    """

    def __init__(self, title: str, body: str) -> None:
        super().__init__()
        self._title = title
        self._body = body

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm"):
            yield Label(self._title, id="confirm-title")
            yield Label(self._body, id="confirm-body")
            yield Label("s / Enter  confirmar   ·   n / Esc  cancelar", id="confirm-hint")

    def action_confirm(self) -> None:
        self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(False)


def selection_marker(selected: bool) -> str:
    """Prefijo que marca el elemento seleccionado en una lista."""
    return "▸ " if selected else "  "
