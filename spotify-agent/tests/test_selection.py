"""Una prueba por regla de selección, con sus bordes. Datos ficticios."""

import unittest

from spotify_agent.selection import MAX_MS, MIN_MS, Candidate, select, song_key


def track(n, artist=None, **changes):
    values = dict(id=f"id{n}", title=f"Tema {n}", artists=(artist or f"Artista {n}",),
                  explicit=False, duration_ms=200_000, reason="prueba")
    return Candidate(**{**values, **changes})


def pick(tracks, **changes):
    values = dict(blocked_ids=set(), blocked_songs=set(), playlist_artists=set(), liked_artists=set(),
                  allow_explicit=True, limit=5)
    return [t.id for t in select(tracks, **{**values, **changes})]


class SelectionTests(unittest.TestCase):
    def test_limit_is_a_maximum(self):
        self.assertEqual(len(pick([track(n) for n in range(9)])), 5)
        self.assertEqual(pick([track(1)]), ["id1"])
        self.assertEqual(pick([]), [])

    def test_duration_edges_and_unknown(self):
        rows = [track(1, duration_ms=MIN_MS), track(2, duration_ms=MIN_MS - 1), track(3, duration_ms=MAX_MS),
                track(4, duration_ms=MAX_MS + 1), track(5, duration_ms=None)]
        self.assertEqual(pick(rows), ["id1", "id3"])

    def test_unknown_explicit_is_excluded_only_when_filtering(self):
        rows = [track(1, explicit=True), track(2, explicit=None), track(3)]
        self.assertEqual(pick(rows, allow_explicit=False), ["id3"])
        self.assertEqual(len(pick(rows)), 3)

    def test_blocked_and_equivalent_versions_are_excluded(self):
        rows = [track(1), track(2, "Ana", title="Canción - Remastered 2011"), track(3, "Ana", title="CANCION (feat. Luis)")]
        self.assertEqual(pick(rows, blocked_ids={"id1"}), ["id2"])
        self.assertEqual(pick(rows, blocked_ids={"id1"}, blocked_songs={song_key("Canción", ("Ana",))}), [])

    def test_same_title_by_another_artist_is_another_song(self):
        self.assertEqual(len(pick([track(1, title="Hoy"), track(2, title="Hoy")])), 2)

    def test_one_song_per_artist_and_day(self):
        self.assertEqual(pick([track(1, "Ana"), track(2, "ANA"), track(3)]), ["id1", "id3"])

    def test_at_most_two_familiar_artists_and_liked_first(self):
        rows = [track(n) for n in range(6)]
        chosen = pick(rows, playlist_artists={"Artista 0", "Artista 1"}, liked_artists={"Artista 5"})
        self.assertEqual(chosen, ["id5", "id0", "id2", "id3", "id4"])


if __name__ == "__main__":
    unittest.main()
