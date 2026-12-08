"""Punto de entrada de TypeSong.

Uso:

    typesong              # abre la TUI
    typesong buscar X     # busca una canción desde la terminal
    typesong biblioteca   # lista lo instalado
"""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="typesong",
        description="Type trainer de canciones en inglés con traducción al español.",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("tui", help="abre la interfaz (por defecto)")

    p_search = sub.add_parser("buscar", help="busca una canción e imprime los resultados")
    p_search.add_argument("termino", help="artista o título")

    sub.add_parser("biblioteca", help="lista las canciones instaladas")

    args = parser.parse_args(argv)

    if args.command == "buscar":
        return _cmd_search(args.termino)
    if args.command == "biblioteca":
        return _cmd_library()

    return _run_tui()


def _run_tui() -> int:
    from .app import TypeSongApp

    app = TypeSongApp()
    app.run()
    return 0


def _cmd_search(term: str) -> int:
    from .http import Http
    from .search import search

    with Http() as http:
        results = search(http, term)

    if not results:
        print(f"Sin resultados para {term!r}")
        return 1

    for res in results:
        duration = f"{res.duration // 60}:{res.duration % 60:02d}" if res.duration else "--:--"
        genre = f"  [{res.genre}]" if res.genre else ""
        print(f"{res.artist} - {res.title}  ({duration}){genre}")
    return 0


def _cmd_library() -> int:
    from .store import Store

    with Store() as store:
        songs = store.list_songs()
        if not songs:
            print("Biblioteca vacía. Usa 'typesong' y pulsa Ctrl+S para buscar.")
            return 0
        for song in songs:
            best = store.best_record(song.id)
            record = f"  mejor {best.wpm:.0f} ppm" if best else ""
            print(f"{song.display}  ({song.total_lines} líneas, {song.duration_mm_ss()}){record}")
        stats = store.stats()
        print(
            f"\n{len(songs)} canciones · {stats['sessions']} sesiones · "
            f"mejor {stats['best_wpm']:.0f} ppm"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
