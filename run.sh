#!/usr/bin/env bash
# Lanzador de TypeSong.
set -euo pipefail
cd "$(dirname "$0")"
exec .venv/bin/typesong "$@"
