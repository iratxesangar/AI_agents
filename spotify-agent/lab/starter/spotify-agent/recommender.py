"""Deterministic reference recommender. No network calls or LLM. """
import argparse
from collections import Counter
import json
from pathlib import Path


def recommend(snapshot, criteria, feedback=None):
    feedback = feedback or {}
    norm = lambda value: value.strip().casefold()
    known_tracks = {t['id'] for t in snapshot['top'] + snapshot['recent']}
    known_artists = {norm(a) for t in snapshot['top'] + snapshot['recent'] for a in t['artists']}
    preferred = {norm(a) for a in criteria['preferredArtists']}
    excluded = {norm(a) for a in criteria['excludedArtists']}
    genres = {norm(g) for g in criteria['genres']}
    languages = {norm(l) for l in criteria['languages']}
    seen, ranked, rejected = set(), [], []
    for t in snapshot['candidates']:
        artists = [norm(a) for a in t['artists']]
        reason = None
        if t['id'] in seen: reason = 'ID duplicado'
        elif feedback.get(t['id']) == 'dislike': reason = 'Feedback negativo'
        elif excluded.intersection(artists): reason = 'Artista excluido'
        elif not criteria['allowExplicit'] and t['explicit'] is not False: reason = 'Explicit excluido o desconocido'
        elif t['durationMs'] is None or t['durationMs'] > criteria['maxMinutes'] * 60000: reason = 'Duración excesiva o desconocida'
        elif genres and not genres.intersection(norm(g) for g in t['genres']): reason = 'Género incompatible o desconocido'
        elif languages and (t['language'] is None or norm(t['language']) not in languages): reason = 'Idioma incompatible o desconocido'
        elif criteria['onlyUnheard'] and t['id'] in known_tracks: reason = 'Pista conocida en la muestra'
        seen.add(t['id'])
        if reason:
            rejected.append(dict(id=t['id'], reason=reason)); continue
        unheard = t['id'] not in known_tracks
        score = (5 if preferred.intersection(artists) else 0) + (3 if known_artists.intersection(artists) else 0)
        score += 2 if genres else 0
        score += criteria['discovery'] / 20 if unheard else (100 - criteria['discovery']) / 50
        score += 4 if feedback.get(t['id']) == 'like' else 0
        ranked.append(dict(track=t, score=round(score, 2), unheard=unheard))
    counts, selected = Counter(), []
    for row in sorted(ranked, key=lambda r: (-r['score'], r['track']['id'])):
        if len(selected) == criteria['count']: break
        artists = list({norm(a) for a in row['track']['artists']})
        if any(counts[a] >= criteria['maxPerArtist'] for a in artists):
            rejected.append(dict(id=row['track']['id'], reason='Límite por artista')); continue
        counts.update(artists); selected.append(row)
    return dict(engine='baseline-1', selected=selected, rejected=rejected,
                shortfall=criteria['count'] - len(selected), contextApplied=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('criteria', type=Path)
    args = parser.parse_args()
    result = recommend(json.loads(args.snapshot.read_text(encoding='utf8')), json.loads(args.criteria.read_text(encoding='utf8')))
    print(json.dumps(result, ensure_ascii=False, indent=2))
