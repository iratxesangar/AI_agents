"""Ejecución diaria en Mac con launchd, y avisos del sistema."""

from __future__ import annotations

import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import time

from .client import KIT, ROOT
from .store import Store, StoreError

LABEL = "local.spotify-agent.daily"


def plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / (LABEL + ".plist")


def job(app: Path, home: Path, hour: int) -> dict:
    """Cuatro horas de margen: si falla la red, repite; si ya está hecho, termina."""
    return dict(
        Label=LABEL, ProgramArguments=[sys.executable, "-m", "spotify_agent", "--programada"],
        WorkingDirectory=str(app), EnvironmentVariables=dict(SPOTIFY_AGENT_HOME=str(home)),
        StartCalendarInterval=[dict(Hour=hour + step, Minute=0) for step in range(4)],
        RunAtLoad=True, ProcessType="Background",
        StandardOutPath="/dev/null", StandardErrorPath=str(home / "launchd.log"))


def copy_app(store: Store) -> Path:
    """Copia fija: cambiar de rama en el repositorio no altera la tarea instalada."""
    app = store.path("app")
    shutil.rmtree(app, ignore_errors=True)
    shutil.copytree(ROOT / "spotify_agent", app / "spotify_agent", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(KIT / "collect.py", app / "collect.py")
    return app


def launchctl(*args) -> bool:
    return subprocess.run(["launchctl", *args], capture_output=True).returncode == 0


def require_mac():
    if sys.platform != "darwin":
        raise StoreError("La ejecución diaria solo se puede instalar en un Mac.")


def install(store: Store, hour: int) -> None:
    require_mac()
    if not KIT.exists():
        raise StoreError("Instala desde la carpeta del repositorio, no desde la copia instalada.")
    domain, path = f"gui/{os.getuid()}", plist_path()
    launchctl("bootout", f"{domain}/{LABEL}")
    app = copy_app(store)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(plistlib.dumps(job(app, store.home, hour)))
    for _ in range(5):  # bootout termina en segundo plano.
        if launchctl("bootstrap", domain, str(path)):
            return
        time.sleep(1)
    path.unlink()
    raise StoreError("El Mac no ha aceptado la tarea diaria. No ha quedado instalada.")


def uninstall() -> None:
    require_mac()
    target = f"gui/{os.getuid()}/{LABEL}"
    launchctl("bootout", target)
    plist_path().unlink(missing_ok=True)
    for _ in range(5):
        if not launchctl("print", target):
            return
        time.sleep(1)
    raise StoreError("La tarea sigue activa. Reinicia el Mac: ya no volverá a cargarse.")


def installed() -> bool:
    return sys.platform == "darwin" and launchctl("print", f"gui/{os.getuid()}/{LABEL}")


def notify(message: str) -> None:
    if sys.platform != "darwin":
        return
    # El texto va como argumento, nunca dentro del script.
    script = 'on run argv\ndisplay notification (item 1 of argv) with title "Agente de Spotify"\nend run'
    try:
        subprocess.run(["osascript", "-e", script, message], capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass
