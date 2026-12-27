"""Añade canciones nuevas a tus listas de Spotify, una vez al día."""

from __future__ import annotations

import argparse
from datetime import datetime
import sys

from . import macos
from .client import Client, SpotifyError, collect, write_scopes, READ_SCOPES
from .runner import day_complete, render, run
from .selection import MAX_PLAYLISTS
from .store import Store, StoreError, valid_style, validate_config


def ask(question, parse):
    while True:
        try:
            return parse(input(question).strip())
        except ValueError as error:
            print(f"  {error}")


def parse_numbers(text, total):
    parts = text.replace(",", " ").split()
    if not parts or not all(p.isdecimal() and 1 <= int(p) <= total for p in parts):
        raise ValueError(f"Escribe números del 1 al {total}, separados por comas.")
    numbers = list(dict.fromkeys(map(int, parts)))
    if len(numbers) > MAX_PLAYLISTS:
        raise ValueError(f"Elige como máximo {MAX_PLAYLISTS} listas.")
    return numbers


def parse_styles(text, client):
    styles = list(dict.fromkeys(s.strip().lower() for s in text.split(",") if s.strip()))
    if not 1 <= len(styles) <= 3 or not all(map(valid_style, styles)):
        raise ValueError("Escribe entre uno y tres estilos, separados por comas.")
    for style in styles:
        if not client.by_style(style)[0]:
            raise ValueError(f"Spotify no encuentra canciones del estilo «{style}». Prueba en inglés o con otro nombre.")
    return styles


def parse_yes_no(text, default):
    answer = text.lower() or default
    if answer not in ("s", "si", "sí", "n", "no"):
        raise ValueError("Responde s o n.")
    return answer.startswith("s")


def parse_hour(text):
    text = text or "10"
    if not text.isdecimal() or int(text) > 20:
        raise ValueError("Escribe una hora entre 0 y 20.")
    return int(text)


def configure(store):
    client_id = collect.load_client_id()
    client = Client(client_id, collect.authorize(client_id, READ_SCOPES))
    playlists = client.own_playlists()
    if not playlists:
        raise StoreError("No encuentro listas tuyas. Las colaborativas no se pueden usar.")
    print("\nTus listas:")
    for number, playlist in enumerate(playlists, 1):
        print(f"  {number}. {playlist['name']}")
    numbers = ask(f"¿En cuáles añado canciones? (hasta {MAX_PLAYLISTS}, separadas por comas): ",
                  lambda text: parse_numbers(text, len(playlists)))
    chosen = [playlists[n - 1] for n in numbers]
    print("\nEscribe los estilos como los usa Spotify, por ejemplo: indie pop, flamenco, techno")
    rows = [dict(id=p["id"], name=p["name"],
                 styles=ask(f"Estilos de «{p['name']}»: ", lambda text: parse_styles(text, client))) for p in chosen]
    explicit = ask("¿Incluyo canciones con letra explícita? [S/n]: ", lambda text: parse_yes_no(text, "s"))
    hour = ask("¿A qué hora? [10]: ", parse_hour)
    config = validate_config(dict(version=1, client_id=client_id, hour=hour, allow_explicit=explicit, playlists=rows))
    print("\nAhora Spotify te pedirá permiso para modificar tus listas.")
    token = collect.authorize(client_id, write_scopes(chosen))
    if not token.get("refresh_token"):
        raise StoreError("Spotify no ha devuelto una sesión renovable. No se ha guardado nada.")
    with store.lock():
        store.write_json("session.json", dict(refresh_token=token["refresh_token"]))
        store.write_json("config.json", config)
    print("Configuración guardada. No se ha añadido nada.\nSiguiente paso: python3 -m spotify_agent --simular")
    return 0


def deliver(store, origin, simulate=False):
    now = datetime.now().astimezone()
    with store.lock():
        config = store.config()
        scheduled = origin == "scheduled"
        if scheduled and (now.hour < config["hour"] or day_complete(config, store.state(), now.date().isoformat())):
            return 0
        try:
            client = Client.from_store(config["client_id"], store)
            report = run(client, config, store, now=now, origin=origin, simulate=simulate)
        except SpotifyError as error:
            report = dict(day=now.date().isoformat(), simulate=simulate, lists=[], error=str(error),
                          error_reason=error.reason)
        text = render(report)
        if not simulate:
            # Un segundo intento del mismo día completa el informe, no lo sustituye.
            last = store.path("last.txt")
            earlier = last.read_text(encoding="utf8") if last.exists() else ""
            same_day = earlier.splitlines()[:1] == text.splitlines()[:1]
            store.write("last.txt", earlier + "\n" + text if same_day else text)
    if not scheduled:
        print(text)
    else:
        announce(report)
    return 1 if report["error"] else 0


def announce(report):
    added = sum(row["added"] for row in report["lists"])
    if report.get("error_reason") == "invalid_grant":
        macos.notify("Hay que volver a autorizar Spotify. Ejecuta --configurar.")
    elif added:
        macos.notify(f"He añadido {added} canciones nuevas a tus listas.")
    if any(row["review"] and row["review"]["first"] for row in report["lists"]):
        macos.notify("Una lista ha llegado a cinco horas. Puedes revisarla cuando quieras.")


def status(store):
    config = store.config()
    print("Tarea diaria: " + (f"instalada, a las {config['hour']}:00" if macos.installed() else "no instalada"))
    last = store.path("last.txt")
    print("\n" + last.read_text(encoding="utf8") if last.exists() else "Todavía no hay entregas.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m spotify_agent", description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for flag, text in (("configurar", "Elige listas, estilos y hora, y autoriza el acceso."),
                       ("simular", "Muestra qué añadiría hoy, sin añadir nada."),
                       ("ejecutar", "Añade ahora la entrega de hoy."),
                       ("instalar", "Activa la entrega diaria. Si ya ha pasado la hora, añade la de hoy."),
                       ("desinstalar", "Desactiva la entrega diaria."),
                       ("estado", "Muestra si está activa y la última entrega."),
                       ("programada", argparse.SUPPRESS)):
        mode.add_argument("--" + flag, action="store_true", help=text)
    args = parser.parse_args(argv)
    store = Store()
    try:
        if args.configurar:
            return configure(store)
        if args.simular:
            return deliver(store, "manual", simulate=True)
        if args.ejecutar:
            return deliver(store, "manual")
        if args.programada:
            return deliver(store, "scheduled")
        if args.instalar:
            hour = store.config()["hour"]
            macos.install(store, hour)
            print(f"Entrega diaria activada a las {hour}:00. Para pararla: python3 -m spotify_agent --desinstalar")
            return 0
        if args.desinstalar:
            macos.uninstall()
            print("Entrega diaria desactivada. Tus listas no cambian.")
            return 0
        return status(store)
    except (StoreError, SpotifyError) as error:
        print(error, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelado.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
