"""Acceso a Spotify. La única escritura posible es añadir al final de una lista."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

from .selection import Candidate, normalize

ROOT = Path(__file__).resolve().parent.parent
KIT = ROOT / "lab" / "starter" / "spotify-agent"
if KIT.exists():  # En la copia instalada, collect.py está junto al paquete.
    sys.path.insert(0, str(KIT))
import collect  # noqa: E402
from collect import SpotifyError  # noqa: E402

READ_SCOPES = collect.SCOPES + " playlist-read-private"


def write_scopes(playlists) -> str:
    """Pide modificar listas públicas solo si se ha elegido alguna."""
    scopes = READ_SCOPES + " playlist-modify-private"
    if any(p["public"] is not False for p in playlists):
        scopes += " playlist-modify-public"
    return scopes


@dataclass(frozen=True)
class Contents:
    uris: tuple[str, ...]
    songs: tuple[tuple[str, tuple[str, ...]], ...]
    duration_ms: int
    duration_complete: bool


class IncompleteRead(SpotifyError):
    pass


class Client(collect.SpotifyReader):
    def __init__(self, client_id, token, store=None):
        super().__init__(client_id, token)
        self.store = store

    @classmethod
    def from_store(cls, client_id, store):
        saved = store.read_json("session.json")
        if not saved:
            raise SpotifyError("Falta la autorización. Ejecuta: python3 -m spotify_agent --configurar",
                               reason="invalid_grant")
        return cls(client_id, dict(refresh_token=saved["refresh_token"], expires_in=0), store)

    def token_changed(self):
        # Spotify puede cambiar el refresh token y anular el anterior: se guarda en el acto.
        if self.store:
            self.store.write_json("session.json", dict(refresh_token=self.token["refresh_token"]))

    def pages(self, path, params, limit, max_pages=100):
        for page in range(max_pages):
            data = self.get(path, dict(params, limit=limit, offset=page * limit))
            try:
                yield data["items"], data["total"]
                if not data["next"]:
                    return
            except (KeyError, TypeError):
                raise IncompleteRead("Spotify ha enviado una lista con un formato inesperado.") from None
        raise IncompleteRead("Una lista es demasiado larga para leerla entera.")

    def own_playlists(self):
        me = self.get("me", {})["id"]
        return [dict(id=p["id"], name=p["name"], public=p.get("public"))
                for items, _ in self.pages("me/playlists", {}, 50) for p in items
                if p and p["owner"]["id"] == me and not p.get("collaborative")]

    def contents(self, playlist_id) -> Contents:
        rows, total = [], 0
        for items, total in self.pages(f"playlists/{playlist_id}/items", {}, 100):
            rows += items
        if len(rows) != total:
            raise IncompleteRead("No se ha podido leer la lista completa.")
        uris, songs, duration, complete = [], [], 0, True
        for row in rows:
            track = (row or {}).get("item") or {}
            uris.append(track.get("uri") or "desconocida")
            if track.get("name") and track.get("artists"):
                songs.append((track["name"], tuple(a["name"] for a in track["artists"] if a.get("name"))))
            if type(track.get("duration_ms")) is int:
                duration += track["duration_ms"]
            else:
                complete = False
        return Contents(tuple(uris), tuple(songs), duration, complete)

    def liked_artists(self):
        items = self.get("me/top/tracks", dict(time_range="medium_term", limit=50)).get("items", [])
        items = items + [row.get("track") for row in
                         self.get("me/player/recently-played", dict(limit=50)).get("items", [])]
        return {a["name"] for t in items if t for a in t.get("artists", []) if a.get("name")}

    def _search(self, query, offset, reason):
        found = self.get("search", dict(q=query, type="track", limit=10, offset=offset)).get("tracks") or {}
        result = []
        for raw in found.get("items") or []:
            track = collect.normalize(raw)
            if track and re.fullmatch(r"[0-9A-Za-z]+", track["id"]) and raw.get("is_playable") is not False:
                result.append(Candidate(track["id"], track["title"], tuple(track["artists"]),
                                        track["explicit"], track["durationMs"], reason))
        return result, found.get("total") or 0

    def by_style(self, style, offset=0):
        return self._search(f'genre:"{style}"', offset, f"Spotify la clasifica en «{style}»")

    def by_artist(self, artist, offset=0):
        rows, total = self._search('artist:"%s"' % artist.replace('"', " "), offset, f"{artist} ya está en la lista")
        return [c for c in rows if normalize(artist) in map(normalize, c.artists)], total

    def append(self, playlist_id, uris):
        """Una sola petición, sin reintentos. Traduce el resultado para WriteGate."""
        try:
            answer = collect.json_request(
                f"{collect.API}playlists/{playlist_id}/items", json.dumps(dict(uris=list(uris))).encode(),
                {**self.headers(), "Content-Type": "application/json"})
        except SpotifyError as error:
            code = {401: "UNAUTHORIZED", 429: "RATE_LIMITED", 400: "INVALID_ARGUMENT",
                    403: "NOT_PERMITTED", 404: "NOT_FOUND"}.get(error.status, "UNKNOWN_ERROR")
            return dict(is_error=True, error_code=code, retry_after=error.retry_after)
        return dict(is_error=not (isinstance(answer, dict) and answer.get("snapshot_id")))
