"""Configuración, sesión y registro privados. Viven fuera del repositorio."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
from pathlib import Path
import re

from .selection import MAX_PLAYLISTS


class StoreError(RuntimeError):
    """Mensaje que se puede mostrar a la persona."""


def valid_style(text: str) -> bool:
    return bool(re.fullmatch(r"[\w&'/+.\- ]{2,50}", text))


def validate_config(data) -> dict:
    """Contrato estricto: un campo de más, de menos o de otro tipo se rechaza."""
    def check(ok):
        if not ok:
            raise StoreError("La configuración no es válida. Ejecuta de nuevo: python3 -m spotify_agent --configurar")

    check(isinstance(data, dict) and set(data) == {"version", "client_id", "hour", "allow_explicit", "playlists"})
    check(data["version"] == 1 and isinstance(data["allow_explicit"], bool))
    check(isinstance(data["client_id"], str) and re.fullmatch(r"[0-9a-f]{32}", data["client_id"]))
    check(type(data["hour"]) is int and 0 <= data["hour"] <= 20)
    rows = data["playlists"]
    check(isinstance(rows, list) and 1 <= len(rows) <= MAX_PLAYLISTS)
    for row in rows:
        check(isinstance(row, dict) and set(row) == {"id", "name", "styles"})
        check(isinstance(row["id"], str) and re.fullmatch(r"[0-9A-Za-z]{1,64}", row["id"]))
        check(isinstance(row["name"], str) and isinstance(row["styles"], list) and 1 <= len(row["styles"]) <= 3)
        check(all(isinstance(s, str) and valid_style(s) for s in row["styles"]))
    check(len({row["id"] for row in rows}) == len(rows))
    return data


class Store:
    def __init__(self, home: Path | None = None):
        self.home = home or Path(os.environ.get("SPOTIFY_AGENT_HOME") or Path.home() / ".spotify-agent")

    def path(self, name: str) -> Path:
        self.home.mkdir(parents=True, exist_ok=True)
        self.home.chmod(0o700)
        return self.home / name

    def write(self, name: str, text: str) -> None:
        """Sustituye el fichero de una vez: un corte no deja medio registro."""
        path = self.path(name)
        temporary = path.with_name(path.name + ".tmp")
        with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)

    def read_json(self, name: str):
        path = self.path(name)
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf8"))
        except ValueError:
            # Sin registro fiable se podrían repetir canciones: mejor parar.
            raise StoreError(f"No se puede leer {path}. No se ha añadido nada.") from None

    def write_json(self, name: str, data) -> None:
        self.write(name, json.dumps(data, ensure_ascii=False, indent=1))

    def config(self) -> dict:
        data = self.read_json("config.json")
        if data is None:
            raise StoreError("Falta la configuración. Ejecuta: python3 -m spotify_agent --configurar")
        return validate_config(data)

    def state(self) -> dict:
        """days: fecha → lista → {status, ids}; added: todo lo añadido alguna vez."""
        return self.read_json("state.json") or {
            "version": 1, "days": {}, "added": [], "reviewed": [], "wait_until": 0}

    def log(self, row: dict) -> None:
        with open(self.path("runs.jsonl"), "a", encoding="utf8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    @contextlib.contextmanager
    def lock(self):
        with open(self.path("lock"), "w") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise StoreError("Ya hay otra ejecución en marcha.") from None
            yield
