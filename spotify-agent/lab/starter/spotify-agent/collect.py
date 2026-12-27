"""Small read-only Spotify collector. Python 3.11+, standard library only.
Tokens remain in process memory. No client secret or token cache is used.
"""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import re
from pathlib import Path
import secrets
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen
import uuid
import webbrowser

ACCOUNTS = 'https://accounts.spotify.com'
API = 'https://api.spotify.com/v1/'
PORT = 8765
AUTH_TIMEOUT = 180
ENV_FILE = Path(__file__).resolve().parent / '.env'  # Ignored by Git.
SCOPES = 'user-top-read user-read-recently-played'


class SpotifyError(RuntimeError):
    """Message safe to show: never contains tokens, headers or the callback URL.

    status is None when no HTTP answer arrived, so a write may or may not have been applied.
    """

    def __init__(self, message, status=None, reason=None, retry_after=None):
        super().__init__(message)
        self.status, self.reason, self.retry_after = status, reason, retry_after


def http_error(error):
    """Convert an HTTP failure into a SpotifyError with a safe message."""
    try:
        body = json.loads(error.read())
    except (ValueError, OSError):
        body = {}
    detail = body.get('error') if isinstance(body, dict) else None
    info = detail if isinstance(detail, dict) else {}
    reason = info.get('reason') if info else detail if isinstance(detail, str) else None
    retry = error.headers.get('Retry-After') or ''
    return SpotifyError(explain(error.code, info, reason, retry), status=error.code, reason=reason,
                        retry_after=int(retry) if retry.isdecimal() else None)


def explain(code, info, reason, retry):
    if code == 429:
        retry = retry or 'un número desconocido de'
        limit = 'Has agotado la cuota de Spotify' if reason == 'QUOTA_EXCEEDED' else 'Demasiadas peticiones seguidas'
        return f'{limit}. Espera al menos {retry} segundos antes de repetir.'
    if reason == 'invalid_client':
        return 'Spotify no reconoce el Client ID. Cópialo de nuevo del panel y ejecuta --setup.'
    if reason == 'invalid_grant':
        return 'La autorización ha caducado o se ha retirado. Repite el comando para autorizar de nuevo.'
    if code == 401:
        return 'Spotify ha rechazado la sesión (401). Repite el comando para autorizar de nuevo.'
    if code == 403:
        if 'premium' in str(info.get('message', '')).casefold():
            return 'Spotify indica que hace falta Premium (403) en la cuenta propietaria de la app.'
        return ('Spotify ha denegado el acceso (403). Comprueba que la cuenta propietaria de la app tiene Premium '
                'y que tu usuario figura en User Management.')
    return f'Spotify ha respondido con un error ({code}). Las capturas anteriores no se han modificado.'


def json_request(url, data=None, headers=None):
    request = Request(url, data=data, headers=headers or {})
    try:
        with urlopen(request, timeout=20) as response:
            return json.load(response)
    except HTTPError as error:
        raise http_error(error) from None
    except URLError as error:
        if 'CERTIFICATE_VERIFY_FAILED' in str(error.reason):
            raise SpotifyError('Python no encuentra los certificados del sistema. En Mac, abre la carpeta de Python en '
                               'Aplicaciones y ejecuta «Install Certificates.command».') from None
        raise SpotifyError('No se ha podido conectar con Spotify. Revisa tu conexión a Internet.') from None
    except TimeoutError:
        raise SpotifyError('Spotify no ha respondido a tiempo. Inténtalo más tarde.') from None
    except (OSError, HTTPException):
        raise SpotifyError('Se ha cortado la conexión con Spotify. Inténtalo más tarde.') from None
    except ValueError:
        raise SpotifyError('Spotify ha enviado una respuesta que no se puede leer.') from None


def validate_client_id(value):
    value = value.strip()
    if not re.fullmatch(r'[0-9a-f]{32}', value):
        raise SpotifyError('El Client ID debe tener 32 caracteres (números y letras de la a a la f). '
                           'No pegues el Client Secret: este kit no lo usa.')
    return value


def load_client_id():
    value = os.environ.get('SPOTIFY_CLIENT_ID', '').strip()
    if not value and ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding='utf8').splitlines():
            key, _, content = line.partition('=')
            if key.strip() == 'SPOTIFY_CLIENT_ID':
                value = content.strip()
    if not value:
        raise SpotifyError('Falta el Client ID. Ejecuta primero: python3 collect.py --setup')
    return validate_client_id(value)


def save_client_id(value):
    """Replace only the Client ID line; keep anything else already in .env."""
    value = validate_client_id(value)
    lines = ENV_FILE.read_text(encoding='utf8').splitlines() if ENV_FILE.exists() else []
    lines = [line for line in lines if line.partition('=')[0].strip() != 'SPOTIFY_CLIENT_ID']
    ENV_FILE.write_text('\n'.join(lines + ['SPOTIFY_CLIENT_ID=' + value]) + '\n', encoding='utf8')


def open_callback_server(handler):
    # With PKCE, Spotify accepts any port on a registered loopback address.
    try:
        return HTTPServer(('127.0.0.1', PORT), handler)
    except OSError:
        return HTTPServer(('127.0.0.1', 0), handler)


def authorize(client_id, scopes=SCOPES):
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
                result['error'] = 'Has rechazado la autorización. No se ha leído nada.'
            elif query.get('code'):
                result['code'] = query['code'][0]
            else:
                self.send_response(400); self.end_headers(); return
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.end_headers()
            self.wfile.write('Respuesta recibida. Vuelve al terminal; puedes cerrar esta pestaña.'.encode())

    with open_callback_server(Callback) as server:
        redirect = f'http://127.0.0.1:{server.server_port}/callback'
        url = ACCOUNTS + '/authorize?' + urlencode(dict(
            client_id=client_id, response_type='code', redirect_uri=redirect, scope=scopes,
            state=state, code_challenge_method='S256', code_challenge=challenge))
        server.timeout = 1
        print(f'Autoriza el acceso en el navegador. Espero hasta {AUTH_TIMEOUT} segundos.')
        if not webbrowser.open(url):
            print('No se ha abierto el navegador. Abre esta dirección en este mismo ordenador:\n' + url)
        deadline = time.monotonic() + AUTH_TIMEOUT
        while not result and time.monotonic() < deadline:
            server.handle_request()
    if 'code' not in result:
        raise SpotifyError(result.get('error') or
                           'No ha llegado la autorización. Si el navegador mostró un error, revisa el Client ID y que la '
                           f'Redirect URI registrada sea http://127.0.0.1:{PORT}/callback')
    token = json_request(ACCOUNTS + '/api/token',
                         urlencode(dict(client_id=client_id, grant_type='authorization_code', code=result['code'],
                                        redirect_uri=redirect, code_verifier=verifier)).encode(),
                         {'Content-Type': 'application/x-www-form-urlencoded'})
    missing = set(scopes.split()) - set(token.get('scope', scopes).split())
    if missing:
        raise SpotifyError('Spotify no ha concedido estos permisos: ' + ', '.join(sorted(missing)))
    return token


class SpotifyReader:
    def __init__(self, client_id, token):
        self.client_id = client_id
        self.token = token
        self.expires_at = time.monotonic() + token.get('expires_in', 3600)

    def token_changed(self):
        """Called after each refresh. The kit keeps tokens only in memory."""

    def headers(self):
        if time.monotonic() >= self.expires_at - 60:
            refreshed = json_request(ACCOUNTS + '/api/token',
                                     urlencode(dict(client_id=self.client_id, grant_type='refresh_token',
                                                    refresh_token=self.token['refresh_token'])).encode(),
                                     {'Content-Type': 'application/x-www-form-urlencoded'})
            refreshed.setdefault('refresh_token', self.token['refresh_token'])
            self.token = refreshed
            self.expires_at = time.monotonic() + refreshed.get('expires_in', 3600)
            self.token_changed()
        return {'Authorization': 'Bearer ' + self.token['access_token']}

    def get(self, path, params):
        return json_request(API + path + '?' + urlencode(params), headers=self.headers())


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


def check_access(reader):
    """Try each read once. Reports counts only: no titles, artists or profile data."""
    probes = [
        ('Canciones más escuchadas', 'me/top/tracks', dict(time_range='short_term', limit=20), lambda r: r['items']),
        ('Escuchadas recientemente', 'me/player/recently-played', dict(limit=20), lambda r: r['items']),
        ('Búsqueda en el catálogo', 'search', dict(q='music', type='track', limit=1), lambda r: r['tracks']['items']),
    ]
    results = []
    for name, path, params, items in probes:
        try:
            results.append(dict(name=name, ok=True, count=len(items(reader.get(path, params))), error=None))
        except SpotifyError as error:
            results.append(dict(name=name, ok=False, count=None, error=str(error)))
        except (KeyError, TypeError):
            results.append(dict(name=name, ok=False, count=None, error='Spotify ha enviado un formato inesperado.'))
    return results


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
    parser.add_argument('--query', action='append', help='Catalog query, repeat up to 3 times.')
    parser.add_argument('--window', choices=['short_term', 'medium_term', 'long_term'], default='short_term')
    parser.add_argument('--output', type=Path, default=Path('snapshots'))
    parser.add_argument('--watch', type=int, default=0, help='Optional local loop interval in seconds, minimum 900. Not a cloud schedule.')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--setup', action='store_true', help='Save your Client ID in the local .env file.')
    mode.add_argument('--check', action='store_true', help='Authorize and try each read once. Saves nothing.')
    args = parser.parse_args()
    if args.setup:
        save_client_id(input('Pega el Client ID de tu app de Spotify: '))
        print('Client ID guardado en .env. Siguiente paso: python3 collect.py --check')
        return 0
    if not args.check and not args.query:
        parser.error('--query is required unless you use --setup or --check')
    if args.watch and args.watch < 900:
        parser.error('--watch must be at least 900 seconds')
    client_id = load_client_id()
    reader = SpotifyReader(client_id, authorize(client_id))
    if args.check:
        results = check_access(reader)
        for row in results:
            print(f"OK     {row['name']}: {row['count']} resultados" if row['ok'] else f"FALLO  {row['name']}: {row['error']}")
        if not all(row['ok'] for row in results):
            return 1
        print('Conexión comprobada. No se ha guardado ni modificado nada.')
        return 0
    while True:
        snapshot = collect(reader, args.query, args.window)
        path = write_snapshot(snapshot, args.output)
        print(f'Snapshot saved: {path}. Import it in the lab; genres and language remain unknown.')
        if not args.watch:
            return 0
        # Tokens stay only in process memory. Ctrl+C stops the local monitor.
        time.sleep(args.watch)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print('Collector stopped. No Spotify changes were made.')
    except Exception as error:
        print(str(error))
        raise SystemExit(1)
