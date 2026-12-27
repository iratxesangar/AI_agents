"""Reglas de selección. Funciones puras: sin red, reloj ni ficheros."""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

MAX_PLAYLISTS = 5
MAX_PER_PLAYLIST = 5
MAX_PER_RUN = 25
MAX_FAMILIAR = 2  # Por lista: canciones de artistas que ya están en ella o que escuchas.
MIN_MS, MAX_MS = 60_000, 600_000
REVIEW_MS = 18_000_000  # Cinco horas por lista: solo avisa, nunca borra.


@dataclass(frozen=True)
class Candidate:
    id: str
    title: str
    artists: tuple[str, ...]
    explicit: bool | None
    duration_ms: int | None
    reason: str  # Evidencia de encaje que se muestra a la persona.

    @property
    def uri(self) -> str:
        return "spotify:track:" + self.id

    @property
    def url(self) -> str:
        return "https://open.spotify.com/track/" + self.id


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", text))


def song_key(title: str, artists) -> tuple[str, str]:
    """Une versiones de la misma canción: remasterizaciones, directos o «feat.»."""
    base = re.sub(r"\s*[\(\[].*?[\)\]]", "", title)
    base = re.split(r"\s+-\s+", base)[0]
    return normalize(base) or normalize(title), normalize(artists[0]) if artists else ""


def select(candidates, *, blocked_ids, blocked_songs, playlist_artists, liked_artists,
           allow_explicit: bool, limit: int) -> list[Candidate]:
    """Elige hasta `limit`. Devuelve menos si no hay suficientes candidatas válidas."""
    ids, songs = set(blocked_ids), set(blocked_songs)
    present = {normalize(a) for a in playlist_artists}
    liked = {normalize(a) for a in liked_artists}
    eligible = []
    for order, track in enumerate(candidates):
        if track.duration_ms is None or not MIN_MS <= track.duration_ms <= MAX_MS:
            continue
        if not allow_explicit and track.explicit is not False:
            continue
        names = {normalize(a) for a in track.artists}
        eligible.append((-(len(names & liked) > 0), order, names, track))
    chosen, used_artists, familiar = [], set(), 0
    for _, _, names, track in sorted(eligible, key=lambda row: row[:2]):
        if len(chosen) >= limit:
            break
        key = song_key(track.title, track.artists)
        is_familiar = bool(names & (present | liked))
        if track.id in ids or key in songs or names & used_artists:
            continue
        if is_familiar and familiar >= MAX_FAMILIAR:
            continue
        chosen.append(track)
        ids.add(track.id)
        songs.add(key)
        used_artists |= names
        familiar += is_familiar
    return chosen
