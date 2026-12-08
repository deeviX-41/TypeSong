#!/usr/bin/env bash
# TypeSong — entorno de desarrollo
#
# Este Python (3.14 de Debian) viene sin `pip` y sin `ensurepip`, por lo que
# `python3 -m venv` falla. El rodeo: crear el venv sin pip y usar el
# bootstrap oficial de PyPA para instalarlo dentro.

set -euo pipefail

cd "$(dirname "$0")"

VENV=".venv"
PY="$VENV/bin/python"

echo "==> Creando entorno virtual en $VENV"
if [ ! -d "$VENV" ]; then
    python3 -m venv --without-pip "$VENV"
fi

if ! "$PY" -m pip --version >/dev/null 2>&1; then
    echo "==> Instalando pip (bootstrap oficial de PyPA)"
    TMP="$(mktemp -t typesong-pip-XXXXXX.py)"
    curl -sSL https://bootstrap.pypa.io/get-pip.py -o "$TMP"
    "$PY" "$TMP" -q
    rm -f "$TMP"
fi

echo "==> Instalando dependencias"
"$PY" -m pip install -q --upgrade pip
"$PY" -m pip install -q -e ".[dev]"

echo
echo "==> Listo. Para jugar:"
echo "    ./run.sh              # o: $VENV/bin/typesong"
