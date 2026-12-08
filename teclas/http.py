"""Cliente HTTP compartido.

Un solo ``httpx.Client`` con timeouts y reintentos, para que los tres
proveedores externos (iTunes, lrclib, traductores) compartan comportamiento.
"""

from __future__ import annotations

import time

import httpx

TIMEOUT = httpx.Timeout(15.0, connect=8.0)
HEADERS = {
    "User-Agent": "TypeSong/0.1 (+https://github.com/deeviX-41/TypeSong)",
    "Accept-Language": "en,es",
}


class Http:
    """Cliente HTTP con reintentos exponenciales."""

    def __init__(self, retries: int = 3, delay: float = 0.6) -> None:
        self.client = httpx.Client(timeout=TIMEOUT, headers=HEADERS, follow_redirects=True)
        self.retries = retries
        self.delay = delay

    def get_json(self, url: str, params: dict | None = None) -> dict | list | None:
        """GET que devuelve JSON, o ``None`` si falla tras los reintentos."""
        last: Exception | None = None
        for attempt in range(self.retries):
            try:
                resp = self.client.get(url, params=params)
                resp.raise_for_status()
                return resp.json()
            except Exception as exc:  # noqa: BLE001 - red es volátil
                last = exc
                if attempt < self.retries - 1:
                    time.sleep(self.delay * (2**attempt))
        self.last_error = last
        return None

    def get_text(self, url: str, params: dict | None = None) -> str | None:
        """GET que devuelve texto plano, o ``None`` si falla."""
        last: Exception | None = None
        for attempt in range(self.retries):
            try:
                resp = self.client.get(url, params=params)
                resp.raise_for_status()
                return resp.text
            except Exception as exc:  # noqa: BLE001
                last = exc
                if attempt < self.retries - 1:
                    time.sleep(self.delay * (2**attempt))
        self.last_error = last
        return None

    def close(self) -> None:
        self.client.close()

    def __enter__(self) -> Http:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
