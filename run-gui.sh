#!/usr/bin/env bash
# Lanza TypeSong en una ventana de Alacritty con la fuente a 16.
#
# En una TUI de terminal el tamaño de fuente lo fija el emulador, no la
# aplicación: por eso se abre Alacritty con -o font.size=16 solo para
# TypeSong. Tu configuración global de Alacritty no se toca.

set -euo pipefail
cd "$(dirname "$0")"

FONT_SIZE="${TYPESONG_FONT_SIZE:-16}"

if ! [ -x ".venv/bin/typesong" ]; then
    echo "No está instalado el entorno. Ejecuta primero ./setup.sh"
    exit 1
fi

if command -v alacritty >/dev/null 2>&1; then
    exec alacritty \
        --title "TypeSong" \
        -o "font.size=${FONT_SIZE}" \
        -e .venv/bin/typesong "$@"
fi

echo "Alacritty no está instalado; se abre en la terminal actual."
echo "Para fuente 16 instala Alacritty o ajusta la fuente de tu terminal."
exec ./run.sh "$@"
