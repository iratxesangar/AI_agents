"""Small read-only Spotify collector. Python 3.11+, standard library only.
Tokens remain in process memory. No client secret or token cache is used.
"""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
import time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen
import uuid
import webbrowser

REDIRECT = 'http://127.0.0.1:8765/callback'
SCOPES = 'user-top-read user-read-recently-played'


def json_request(url, data=None, headers=None):
    request = Request(url, data=data, headers=headers or {})
    try:
        with urlopen(request, timeout=20) as response:
            return json.load(response)
    except HTTPError as error:
        # Do not print request headers, tokens or the callback URL.
        if error.code == 429:
            retry = error.headers.get('Retry-After', 'unknown')
            raise RuntimeError(f'Spotify rate limit: wait at least {retry} seconds before retrying.') from None
        if error.code in (401, 403):
            raise RuntimeError(f'Spotify authorization failed ({error.code}); check consent, scopes and app eligibility.') from None
        raise RuntimeError(f'Spotify request failed ({error.code}); the previous snapshot has not been replaced.') from None


def authorize(client_id):
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            valid = parsed.path == '/callback' and secrets.compare_digest(query.get('state', [''])[0], state)
            if not valid:
                self.send_response(400); self.end_headers(); self.wfile.write(b'Invalid OAuth state.'); return
            if query.get('error'):
                result['error'] = 'Authorization declined.'
            elif query.get('code'):
                result['code'] = query['code'][0]
            else:
                self.send_response(400); self.end_headers(); return
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.end_headers()
            self.wfile.write('Autorización recibida. Puedes cerrar esta pestaña.'.encode())

    params = dict(client_id=client_id, response_type='code', redirect_uri=REDIRECT, scope=SCOPES,
                  state=state, code_challenge_method='S256', code_challenge=challenge)
    with HTTPServer(('127.0.0.1', 8765), Callback) as server:
        server.timeout = 1
        webbrowser.open('https://accounts.spotify.com/authorize?' + urlencode(params))
        print('Complete Spotify authorization in your local browser. Waiting up to 180 seconds.')
        deadline = time.monotonic() + 180
        while not result and time.monotonic() < deadline:
            server.handle_request()
    if 'code' not in result:
        raise RuntimeError(result.get('error', 'Authorization timed out.'))
    return json_request('https://accounts.spotify.com/api/token',
                        urlencode(dict(client_id=client_id, grant_type='authorization_code', code=result['code'],
                                       redirect_uri=REDIRECT, code_verifier=verifier)).encode(),
                        {'Content-Type': 'application/x-www-form-urlencoded'})


class SpotifyReader:
    def __init__(self, client_id, token):
        self.client_id = client_id
        self.token = token
        self.expires_at = time.monotonic() + token.get('expires_in', 3600)

    def get(self, path, params):
        if time.monotonic() >= self.expires_at - 60:
            refreshed = json_request('https://accounts.spotify.com/api/token',
                                     urlencode(dict(client_id=self.client_id, grant_type='refresh_token',
                                                    refresh_token=self.token['refresh_token'])).encode(),
                                     {'Content-Type': 'application/x-www-form-urlencoded'})
            refreshed.setdefault('refresh_token', self.token['refresh_token'])
            self.token = refreshed
            self.expires_at = time.monotonic() + refreshed.get('expires_in', 3600)
        return json_request('https://api.spotify.com/v1/' + path + '?' + urlencode(params),
                            headers={'Authorization': 'Bearer ' + self.token['access_token']})


def normalize(track):
    if not isinstance(track, dict) or not track.get('id') or track.get('is_local'):
        return None
    artists = [a['name'] for a in track.get('artists', []) if a.get('name')]
    if not track.get('name') or not artists:
        return None
    url = track.get('external_urls', {}).get('spotify')
    if url:
        parsed = urlparse(url)
        if parsed.scheme != 'https' or parsed.netloc != 'open.spotify.com' or parsed.path != '/track/' + track['id']:
            url = None
    explicit = track.get('explicit')
    duration = track.get('duration_ms')
    return dict(id=track['id'], title=track['name'], artists=artists, url=url,
                explicit=explicit if isinstance(explicit, bool) else None,
                durationMs=duration if type(duration) is int and duration >= 0 else None,
                genres=[], language=None)  # Do not infer unsupported attributes.


def collect(reader, queries, window='short_term'):
    top_response = reader.get('me/top/tracks', dict(time_range=window, limit=20))
    recent_response = reader.get('me/player/recently-played', dict(limit=20))
    top = [x for t in top_response.get('items', []) if (x := normalize(t))]
    recent = [x for row in recent_response.get('items', []) if (x := normalize(row.get('track')))]
    candidates = {}
    for query in queries[:3]:
        response = reader.get('search', dict(q=query, type='track', limit=10))
        for track in response.get('tracks', {}).get('items', []):
            normalized = normalize(track)
            if normalized:
                candidates[normalized['id']] = normalized
    return dict(id=str(uuid.uuid4()), version=1, source='spotify-web-api',
                capturedAt=datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
                window=window, top=top, recent=recent, candidates=list(candidates.values()))


def write_snapshot(snapshot, directory):
    directory.mkdir(parents=True, exist_ok=True)
    try:
        directory.chmod(0o700)
    except OSError:
        pass
    path = directory / ('snapshot-' + snapshot['id'] + '.json')
    # Unique filename prevents accidental replacement of a previous observation.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf8') as handle:
        json.dump(snapshot, handle, ensure_ascii=False, indent=2)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--query', action='append', required=True, help='Catalog query, repeat up to 3 times.')
    parser.add_argument('--window', choices=['short_term', 'medium_term', 'long_term'], default='short_term')
    parser.add_argument('--output', type=Path, default=Path('snapshots'))
    parser.add_argument('--watch', type=int, default=0, help='Optional local loop interval in seconds, minimum 900. Not a cloud schedule.')
    args = parser.parse_args()
    if args.watch and args.watch < 900:
        parser.error('--watch must be at least 900 seconds')
    client_id = os.environ.get('SPOTIFY_CLIENT_ID', '').strip()
    if not client_id:
        parser.error('Set SPOTIFY_CLIENT_ID in your local environment. Never paste tokens into ChatGPT or the lab.')
    reader = SpotifyReader(client_id, authorize(client_id))
    while True:
        snapshot = collect(reader, args.query, args.window)
        path = write_snapshot(snapshot, args.output)
        print(f'Snapshot saved: {path}. Import it in the lab; genres and language remain unknown.')
        if not args.watch:
            break
        # Tokens stay only in process memory. Ctrl+C stops the local monitor.
        time.sleep(args.watch)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('Collector stopped. No Spotify changes were made.')
    except Exception as error:
        print(str(error))
        raise SystemExit(1)
