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


PERCENT_OPTIONS = [10, 25, 50, 75, 100]


class PercentScreen(ModalScreen[int | None]):
    """Elige qué porcentaje de la canción practicar.

    Devuelve el porcentaje (int) o ``None`` si se cancela.
    """

    BINDINGS = [
        Binding("escape", "cancel", "Cancelar"),
        Binding("up", "move(-1)", "Subir", show=False, priority=True),
        Binding("down", "move(1)", "Bajar", show=False, priority=True),
        Binding("enter", "choose", "Elegir", priority=True),
    ]

    CSS = """
    PercentScreen { align: center middle; }
    #percent {
        width: 56;
        height: auto;
        background: $panel;
        border: round $accent;
        padding: 1 2;
    }
    #percent-title { color: $accent; text-style: bold; padding-bottom: 1; }
    #percent-body { color: $text-muted; padding-bottom: 1; }
    #percent-list { height: auto; max-height: 10; border: none; }
    #percent-list > ListItem { padding: 0 1; }
    #percent-list > ListItem.--highlight { background: $accent 20%; }
    #percent-hint { color: $text-muted; padding-top: 1; }
    """

    def __init__(self, song_title: str, default_percent: int = 25) -> None:
        super().__init__()
        self._title = song_title
        self._default = default_percent if default_percent in PERCENT_OPTIONS else 25
        self._labels: list[Label] = []

    def compose(self) -> ComposeResult:
        from textual.widgets import ListItem, ListView

        with Vertical(id="percent"):
            yield Label("¿Cuánto quieres practicar?", id="percent-title")
            yield Label(self._title, id="percent-body")
            items: list[ListItem] = []
            self._labels = []
            for _pct in PERCENT_OPTIONS:
                lab = Label("")
                self._labels.append(lab)
                items.append(ListItem(lab))
            yield ListView(*items, id="percent-list")
            yield Label("↑↓ elegir   ·   Enter empezar   ·   Esc cancelar", id="percent-hint")

    def on_mount(self) -> None:
        from textual.widgets import ListView

        view = self.query_one("#percent-list", ListView)
        idx = PERCENT_OPTIONS.index(self._default)
        view.index = idx
        self._refresh()
        view.focus()

    def _refresh(self) -> None:
        from textual.widgets import ListView

        view = self.query_one("#percent-list", ListView)
        index = view.index
        for i, (lab, pct) in enumerate(zip(self._labels, PERCENT_OPTIONS, strict=False)):
            mark = selection_marker(i == index)
            tag = "  [dim](recomendado)[/dim]" if pct == 25 else ""
            lab.update(f"{mark}{pct}% de la canción{tag}")

    def on_list_view_highlighted(self, _event) -> None:
        self._refresh()

    def action_move(self, delta: int) -> None:
        from textual.widgets import ListView

        view = self.query_one("#percent-list", ListView)
        if not view.children:
            return
        current = view.index if view.index is not None else 0
        view.index = max(0, min(len(view.children) - 1, current + delta))
        self._refresh()

    def action_choose(self) -> None:
        from textual.widgets import ListView

        view = self.query_one("#percent-list", ListView)
        idx = view.index if view.index is not None else PERCENT_OPTIONS.index(self._default)
        idx = max(0, min(len(PERCENT_OPTIONS) - 1, idx))
        self.dismiss(PERCENT_OPTIONS[idx])

    def action_cancel(self) -> None:
        self.dismiss(None)
