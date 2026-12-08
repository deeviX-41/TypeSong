"""Métricas de velocidad y precisión.

Se usa la convención estándar de typing tests: una "palabra" son 5 caracteres.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class TypingStats:
    """Acumula el rendimiento de una sesión de entrenamiento."""

    started_at: float = field(default_factory=time.monotonic)
    chars_typed: int = 0
    chars_correct: int = 0
    errors: int = 0
    lines_done: int = 0
    _last_time: float = field(default_factory=time.monotonic)
    _paused_seconds: float = 0.0

    def key(self, correct: bool) -> None:
        """Registra una pulsación de tecla."""
        now = time.monotonic()
        self.chars_typed += 1
        if correct:
            self.chars_correct += 1
        else:
            self.errors += 1
        self._last_time = now

    def finish_line(self) -> None:
        """Marca el fin de una línea completada."""
        self.lines_done += 1

    @property
    def elapsed(self) -> float:
        """Segundos transcurridos desde el inicio (sin pausas)."""
        return max(time.monotonic() - self.started_at - self._paused_seconds, 0.001)

    @property
    def wpm(self) -> float:
        """Palabras por minuto (5 caracteres = 1 palabra)."""
        return (self.chars_correct / 5) / (self.elapsed / 60)

    @property
    def accuracy(self) -> float:
        """Porcentaje de teclas correctas (0-100)."""
        if not self.chars_typed:
            return 100.0
        return 100.0 * self.chars_correct / self.chars_typed

    @property
    def raw_wpm(self) -> float:
        """Velocidad sin descontar errores (incluye teclas incorrectas)."""
        return (self.chars_typed / 5) / (self.elapsed / 60)

    @property
    def current_wpm(self) -> float:
        """Velocidad de los últimos 5 segundos (la que se muestra en pantalla)."""
        now = time.monotonic()
        window = 5.0
        # Estimación simple: ppm sobre la ventana reciente.
        recent = max(0.0, now - self._last_time)
        if recent > window:
            recent = window
        if recent <= 0:
            return self.wpm
        return (self.chars_typed / 5) / (recent / 60)

    def summary(self) -> str:
        return (
            f"{self.wpm:.0f} ppm · {self.accuracy:.0f}% · "
            f"{self.errors} err · {self.lines_done} líneas"
        )
