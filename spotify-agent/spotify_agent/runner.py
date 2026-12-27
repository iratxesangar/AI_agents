"""Entrega diaria: lee, elige, añade y comprueba. Nunca borra ni reordena."""

from __future__ import annotations

from datetime import datetime
import time
import uuid

from .client import SpotifyError
from .recovery import Outcome, WriteGate, reconcile_append
from .selection import MAX_PER_PLAYLIST, MAX_PER_RUN, REVIEW_MS, select, song_key
from .store import Store

# Estados que cierran la lista por hoy. «pending» y «uncertain» no se reescriben.
CLOSED = {"confirmed", "partial", "empty", "uncertain"}


def track_id(uri: str) -> str:
    return uri.rpartition(":")[2]


def day_complete(config, state, day: str) -> bool:
    done = state["days"].get(day, {})
    return all(done.get(p["id"], {}).get("status") in CLOSED for p in config["playlists"])


def gather(client, playlist, contents, ordinal: int):
    """Estilo primero; después, artistas de la propia lista. La página cambia cada día."""
    groups = []
    for style in playlist["styles"]:
        first, total = client.by_style(style)
        window = min(total, 300) // 10
        page = ordinal % window if window else 0
        groups.append(client.by_style(style, page * 10)[0] if page else first)
        if page:
            groups.append(first)
    artists = sorted({artists[0] for _, artists in contents.songs if artists})
    for step in range(min(2, len(artists))):
        groups.append(client.by_artist(artists[(ordinal * 2 + step) % len(artists)])[0])
    return [track for group in groups for track in group]


def settle_open_writes(state, contents) -> None:
    """Resuelve escrituras sin confirmar leyendo la lista. No vuelve a escribir."""
    for day in state["days"].values():
        for playlist_id, row in day.items():
            if row["status"] not in ("pending", "uncertain") or playlist_id not in contents:
                continue
            present = [i for i in row["ids"] if "spotify:track:" + i in contents[playlist_id].uris]
            if present:
                row["status"] = "confirmed" if len(present) == len(row["ids"]) else "partial"
                state["added"] = sorted({*state["added"], *present})
            else:
                row["status"] = "uncertain"


def run(client, config, store: Store, *, now: datetime, origin: str, simulate: bool = False) -> dict:
    """Con simulate=True solo lee: no escribe en Spotify ni cambia el registro."""
    day, ordinal = now.date().isoformat(), now.date().toordinal()
    state = store.state()
    report = dict(run_id=str(uuid.uuid4()), day=day, origin=origin, simulate=simulate, lists=[], error=None)
    try:
        if state["wait_until"] > time.time():
            raise SpotifyError("Spotify pidió esperar antes de hacer más consultas.", status=429)
        _deliver(client, config, store, state, report, ordinal, simulate)
    except SpotifyError as error:
        report["error"], report["error_reason"] = str(error), error.reason
        if error.status == 429 and error.retry_after and not simulate:
            state["wait_until"] = time.time() + error.retry_after
            store.write_json("state.json", state)
    except (KeyError, TypeError, AttributeError):
        report["error"], report["error_reason"] = "Spotify ha enviado una respuesta con un formato inesperado.", None
    if not simulate:
        # El registro técnico lleva recuentos, sin títulos, nombres ni identificadores de listas.
        store.log(dict(run_id=report["run_id"], at=now.isoformat(timespec="seconds"), origin=origin,
                       ok=report["error"] is None, error=report["error"],
                       lists=[dict(n=n, status=r["status"], proposed=len(r["tracks"]), added=r["added"])
                              for n, r in enumerate(report["lists"], 1)]))
    return report


def _deliver(client, config, store, state, report, ordinal, simulate):
    today = state["days"].setdefault(report["day"], {})
    save = (lambda: None) if simulate else (lambda: store.write_json("state.json", state))
    owned = {p["id"] for p in client.own_playlists()}
    contents, problems = {}, {}
    for playlist in config["playlists"]:
        if playlist["id"] not in owned:
            problems[playlist["id"]] = "La lista ya no está entre las tuyas."
            continue
        try:
            contents[playlist["id"]] = client.contents(playlist["id"])
        except SpotifyError as error:
            if error.status in (401, 429):
                raise
            problems[playlist["id"]] = str(error)
    settle_open_writes(state, contents)
    save()
    # Una canción que ya está en cualquier lista, o que se quitó tras añadirla, no vuelve a entrar.
    blocked_ids = {track_id(u) for c in contents.values() for u in c.uris} | set(state["added"])
    blocked_ids |= {i for r in today.values() for i in r["ids"]}
    blocked_songs = {song_key(title, artists) for c in contents.values() for title, artists in c.songs}
    liked, gate = None, WriteGate()
    budget = MAX_PER_RUN - sum(len(r["ids"]) for r in today.values() if r["status"] in CLOSED)
    for playlist in config["playlists"]:
        pid = playlist["id"]
        row = dict(id=pid, name=playlist["name"], status="", tracks=[], added=0, note=None, review=None)
        report["lists"].append(row)
        if pid in problems:
            row.update(status="blocked", note=problems[pid])
            continue
        if today.get(pid, {}).get("status") in CLOSED:
            row.update(status="already_done", note="La entrega de hoy ya estaba hecha.")
            continue
        before = contents[pid]
        if liked is None:
            liked = client.liked_artists()
        chosen = select(gather(client, playlist, before, ordinal), blocked_ids=blocked_ids, blocked_songs=blocked_songs,
                        playlist_artists={a for _, artists in before.songs for a in artists}, liked_artists=liked,
                        allow_explicit=config["allow_explicit"], limit=min(MAX_PER_PLAYLIST, budget))
        row["tracks"] = chosen
        blocked_ids |= {t.id for t in chosen}
        blocked_songs |= {song_key(t.title, t.artists) for t in chosen}
        budget -= len(chosen)
        if simulate:
            row["status"] = "simulated"
            continue
        if not chosen:
            today[pid] = dict(status="empty", ids=[])
            row.update(status="empty", note="No he encontrado canciones nuevas que cumplan las reglas.")
            save()
            continue
        _write(client, state, today, row, before, gate, save)
        if row["status"] == Outcome.RATE_LIMITED.value:
            raise SpotifyError("Spotify ha pedido esperar. Las listas pendientes se intentarán más tarde.",
                               status=429, retry_after=row.pop("retry_after", None))
        if row["status"] == Outcome.AUTH_REQUIRED.value:
            raise SpotifyError("Spotify ha rechazado la sesión.", status=401)


def _write(client, state, today, row, before, gate, save):
    pid, planned = row["id"], [t.uri for t in row["tracks"]]
    # Se anota ANTES de escribir: si el Mac se apaga aquí, no se repite a ciegas.
    today[pid] = dict(status="pending", ids=[t.id for t in row["tracks"]])
    save()
    answers = []

    def append_once():
        answers.append(client.append(pid, planned))
        return answers[-1]

    decision = gate.execute(pid, append_once)
    if decision.outcome not in (Outcome.CONFIRMED, Outcome.UNCERTAIN):
        del today[pid]  # Rechazo claro: no se añadió nada y se puede intentar más tarde.
        save()
        row.update(status=decision.outcome.value, note="Spotify ha rechazado el cambio. No se ha añadido nada.",
                   retry_after=answers[-1].get("retry_after") if answers else None)
        return
    try:
        after = client.contents(pid)
    except SpotifyError:
        after = None
    present = [u for u in planned if after and u in after.uris]
    if present:
        status = "confirmed" if len(present) == len(planned) else "partial"
        if reconcile_append(before.uris, planned, after.uris).status == "conflict":
            row["note"] = "La lista cambió mientras se añadían las canciones."
    else:
        status, row["note"] = "uncertain", "No puedo confirmar si se han añadido. Lo comprobaré en la próxima ejecución."
    today[pid]["status"] = row["status"] = status
    row["added"] = len(present)
    row["present"] = [track_id(u) for u in present]
    state["added"] = sorted({*state["added"], *row["present"]})
    if after and after.duration_ms >= REVIEW_MS:
        row["review"] = dict(hours=after.duration_ms / 3_600_000, exact=after.duration_complete,
                             first=pid not in state["reviewed"])
        state["reviewed"] = sorted({*state["reviewed"], pid})
    save()


def one_line(text: str) -> str:
    """Los textos del catálogo son datos: una sola línea, sin sintaxis de enlace."""
    return " ".join(str(text).split()).replace("[", "(").replace("]", ")")


def render(report) -> str:
    title = "Propuesta de prueba (no se ha añadido nada)" if report["simulate"] else "Canciones nuevas"
    lines = [f"{title} · {report['day']}"]
    for row in report["lists"]:
        if row["status"] == "already_done":
            lines += ["", f"{one_line(row['name'])}: {row['note']}"]
            continue
        lines += ["", f"{one_line(row['name'])} · https://open.spotify.com/playlist/{row['id']}"]
        for track in row["tracks"]:
            mark = "-" if report["simulate"] or track.id in row.get("present", []) else "- [sin confirmar]"
            lines.append(f"  {mark} {one_line(track.title)}, de {one_line(', '.join(track.artists))}")
            lines.append(f"    {one_line(track.reason)} · {track.url}")
        if row["note"]:
            lines.append("  " + row["note"])
        if row["review"]:
            prefix = "" if row["review"]["exact"] else "al menos "
            lines.append(f"  Esta lista dura {prefix}{row['review']['hours']:.1f} horas."
                         + (" ¿Quieres revisarla? No borraré nada." if row["review"]["first"] else ""))
    if report["error"]:
        lines += ["", "Se ha interrumpido: " + report["error"]]
    return "\n".join(lines) + "\n"
