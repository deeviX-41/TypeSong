"""Prueba visual: renderiza las pantallas a SVG para revisarlas.

Uso:
    .venv/bin/python3 -m tests.preview            # genera los SVG en /tmp/typesong-preview
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from teclas.app import TypeSongApp  # noqa: E402
from teclas.model import Line, Song  # noqa: E402
from teclas.screens.trainer import TrainerScreen  # noqa: E402
from teclas.store import Store  # noqa: E402

OUT = Path("/tmp/typesong-preview")


def demo_song() -> Song:
    song = Song(id="demo", artist="My Chemical Romance", title="Teenagers", duration=161)
    song.lines = [
        Line(
            english="They're gonna clean up your looks",
            spanish="Van a limpiar tu apariencia",
        ),
        Line(
            english="With all the lies in the books",
            spanish="Con todas las mentiras en los libros",
        ),
        Line(
            english="To make a citizen out of you",
            spanish="Para hacer de ti un ciudadano",
        ),
    ]
    return song


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    store = Store("/tmp/typesong-preview/preview.db")

    app = TypeSongApp(store=store)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        app.save_screenshot(str(OUT / "01-home.svg"))

        await pilot.press("ctrl+s")
        await pilot.pause()
        app.save_screenshot(str(OUT / "02-search.svg"))
        await pilot.press("escape")
        await pilot.pause()

        await pilot.press("ctrl+l")
        await pilot.pause()
        app.save_screenshot(str(OUT / "03-library.svg"))
        await pilot.press("escape")
        await pilot.pause()

        await pilot.press("ctrl+p")
        await pilot.pause()
        app.save_screenshot(str(OUT / "04-palette.svg"))
        await pilot.press("escape")
        await pilot.pause()

        # Trainer con una línea a medias.
        screen = TrainerScreen(demo_song(), store, app.http)
        await app.push_screen(screen)
        await pilot.pause()
        for ch in "They're gonna":
            await pilot.press(ch if ch != " " else "space")
        await pilot.pause()
        app.save_screenshot(str(OUT / "05-trainer.svg"))

    print(f"SVG generados en {OUT}")
    for svg in sorted(OUT.glob("*.svg")):
        print(f"  {svg.name}")


if __name__ == "__main__":
    asyncio.run(main())
