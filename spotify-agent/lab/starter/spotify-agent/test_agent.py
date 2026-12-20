import copy
import unittest
from collect import normalize, collect
from recommender import recommend

C = dict(context='Discovery', preferredArtists=[], genres=[], languages=[], excludedArtists=[],
         allowExplicit=False, maxMinutes=7, count=5, maxPerArtist=1, discovery=50, onlyUnheard=False)
T = dict(id='demo-1', title='Synthetic track', artists=['Synthetic artist'], url=None,
         explicit=False, durationMs=180000, genres=[], language=None)

class AgentTests(unittest.TestCase):
    def snapshot(self, tracks):
        return dict(top=[], recent=[], candidates=tracks)

    def test_constraints_and_deduplication(self):
        rows = [T, T, dict(T, id='demo-2', explicit=True), dict(T, id='demo-3', explicit=None)]
        result = recommend(self.snapshot(rows), C)
        self.assertEqual([r['track']['id'] for r in result['selected']], ['demo-1'])
        self.assertEqual(result['shortfall'], 4)

    def test_unknown_language_abstains(self):
        result = recommend(self.snapshot([T]), dict(C, languages=['es']))
        self.assertEqual(result['selected'], [])

    def test_exclusion_before_affinity(self):
        criteria = dict(C, excludedArtists=['synthetic ARTIST'], preferredArtists=['Synthetic artist'])
        self.assertEqual(recommend(self.snapshot([T]), criteria)['selected'], [])

    def test_no_mutation(self):
        snapshot = self.snapshot([T]); before = copy.deepcopy(snapshot)
        recommend(snapshot, C)
        self.assertEqual(snapshot, before)

    def test_normalizer_preserves_unknowns(self):
        track = normalize(dict(id='abc', name='Observed title', artists=[{'name':'Observed artist'}]))
        self.assertIsNone(track['explicit']); self.assertIsNone(track['durationMs']); self.assertIsNone(track['language'])
        self.assertEqual(track['genres'], [])

    def test_untrusted_url_not_forwarded(self):
        track = normalize(dict(id='abc', name='Observed', artists=[{'name':'Artist'}], external_urls={'spotify':'https://evil.example/track/abc'}))
        self.assertIsNone(track['url'])

    def test_collector_only_reads_bounded_endpoints(self):
        class Reader:
            def __init__(self): self.calls=[]
            def get(self, path, params):
                self.calls.append((path,params))
                return {'tracks':{'items':[]}} if path=='search' else {'items':[]}
        reader=Reader(); snapshot=collect(reader,['a','b','c','d'])
        self.assertEqual(len(reader.calls),5)
        self.assertTrue(all(p in {'me/top/tracks','me/player/recently-played','search'} for p,_ in reader.calls))
        self.assertTrue(all(params['limit']<=10 for p,params in reader.calls if p=='search'))
        self.assertEqual(snapshot['source'],'spotify-web-api')

if __name__ == '__main__': unittest.main()
