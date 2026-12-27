"""Access tests against a fake Spotify on this computer. No real account or network."""
import contextlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import urlopen

import collect

CLIENT_ID = '0123456789abcdef' * 2
TRACK = dict(id='demo-1', name='Synthetic track', artists=[dict(name='Synthetic artist')], explicit=False, duration_ms=1000)


class FakeSpotify(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body, headers=None):
        self.send_response(status)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_POST(self):
        form = parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode())
        self.server.token_requests.append(form)
        self.reply(*self.server.token_reply)

    def do_GET(self):
        path = urlparse(self.path).path
        self.server.reads.append((path, self.headers.get('Authorization')))
        default = {'tracks': {'items': [TRACK]}} if path == '/v1/search' else {'items': [TRACK, TRACK]}
        self.reply(*self.server.replies.get(path, (200, default)))


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.fake = HTTPServer(('127.0.0.1', 0), FakeSpotify)
        self.fake.token_requests, self.fake.reads, self.fake.replies = [], [], {}
        self.fake.token_reply = (200, dict(access_token='fake-access', refresh_token='fake-refresh',
                                           expires_in=3600, scope=collect.SCOPES))
        threading.Thread(target=self.fake.serve_forever, daemon=True).start()
        self.addCleanup(self.fake.server_close)
        self.addCleanup(self.fake.shutdown)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.env = Path(folder.name) / '.env'
        base = f'http://127.0.0.1:{self.fake.server_port}'
        self.authorize_query = {}
        for change in (patch.multiple(collect, ACCOUNTS=base, API=base + '/v1/', PORT=0, ENV_FILE=self.env, AUTH_TIMEOUT=5),
                       patch.dict(collect.os.environ, SPOTIFY_CLIENT_ID=''),
                       patch.object(collect.webbrowser, 'open', self.browser(code='fake-code'))):
            change.start()
            self.addCleanup(change.stop)

    def browser(self, state=None, **answer):
        """Simulated person: answers the consent page by calling the local callback."""
        def open_page(url):
            query = {key: value[0] for key, value in parse_qs(urlparse(url).query).items()}
            self.authorize_query = query
            target = query['redirect_uri'] + '?' + urlencode(dict(answer, state=state or query['state']))

            def visit():
                with contextlib.suppress(OSError):
                    urlopen(target, timeout=5).close()
            threading.Thread(target=visit, daemon=True).start()
            return True
        return open_page

    def run_cli(self, *args):
        output = io.StringIO()
        with patch('sys.argv', ['collect.py', *args]), contextlib.redirect_stdout(output):
            code = collect.main()
        return code, output.getvalue()

    def test_setup_then_check_reads_everything_and_saves_nothing(self):
        with patch('builtins.input', return_value=f'  {CLIENT_ID} '):
            self.assertEqual(self.run_cli('--setup')[0], 0)
        code, output = self.run_cli('--check')
        self.assertEqual(code, 0)
        self.assertEqual(output.count('OK '), 3)
        self.assertEqual({path for path, _ in self.fake.reads},
                         {'/v1/me/top/tracks', '/v1/me/player/recently-played', '/v1/search'})
        self.assertTrue(all(auth == 'Bearer fake-access' for _, auth in self.fake.reads))
        for private in ('fake-access', 'fake-refresh', 'fake-code', 'Synthetic'):
            self.assertNotIn(private, output)
        self.assertEqual([p.name for p in self.env.parent.iterdir()], ['.env'])
        self.assertNotIn('fake', self.env.read_text())

    def test_pkce_exchange_matches_challenge_and_never_sends_a_secret(self):
        collect.authorize(CLIENT_ID)
        form = self.fake.token_requests[0]
        digest = collect.hashlib.sha256(form['code_verifier'][0].encode()).digest()
        self.assertEqual(collect.base64.urlsafe_b64encode(digest).decode().rstrip('='), self.authorize_query['code_challenge'])
        self.assertEqual(form['redirect_uri'][0], self.authorize_query['redirect_uri'])
        self.assertNotIn('client_secret', form)
        self.assertEqual(self.authorize_query['scope'], 'user-top-read user-read-recently-played')

    def test_busy_port_uses_another_loopback_port(self):
        with patch.object(collect, 'PORT', self.fake.server_port):
            collect.authorize(CLIENT_ID)
        used = urlparse(self.authorize_query['redirect_uri'])
        self.assertEqual(used.hostname, '127.0.0.1')
        self.assertNotEqual(used.port, self.fake.server_port)

    def test_declined_authorization_reads_nothing(self):
        with patch.object(collect.webbrowser, 'open', self.browser(error='access_denied')):
            with self.assertRaisesRegex(collect.SpotifyError, 'rechazado'):
                collect.authorize(CLIENT_ID)
        self.assertEqual(self.fake.token_requests, [])

    def test_wrong_state_is_ignored(self):
        with patch.object(collect.webbrowser, 'open', self.browser(state='otro', code='x')), \
                patch.object(collect, 'AUTH_TIMEOUT', 1):
            with self.assertRaisesRegex(collect.SpotifyError, 'No ha llegado'):
                collect.authorize(CLIENT_ID)
        self.assertEqual(self.fake.token_requests, [])

    def test_missing_scope_is_reported(self):
        self.fake.token_reply = (200, dict(access_token='x', scope='user-top-read'))
        with self.assertRaisesRegex(collect.SpotifyError, 'user-read-recently-played'):
            collect.authorize(CLIENT_ID)

    def test_one_failed_read_does_not_hide_the_others(self):
        self.env.write_text('SPOTIFY_CLIENT_ID=' + CLIENT_ID)
        self.fake.replies['/v1/me/top/tracks'] = (403, dict(error=dict(message='Active premium subscription required')))
        self.fake.replies['/v1/search'] = (200, {})
        code, output = self.run_cli('--check')
        self.assertEqual(code, 1)
        self.assertEqual((output.count('OK '), output.count('FALLO ')), (1, 2))
        self.assertIn('hace falta Premium', output)
        self.assertNotIn('Conexión comprobada', output)

    def test_quota_differs_from_rate_limit(self):
        for reason, expected in (('QUOTA_EXCEEDED', 'cuota'), (None, 'Demasiadas')):
            self.fake.replies['/v1/search'] = (429, dict(error=dict(reason=reason)), {'Retry-After': '30'})
            with self.assertRaisesRegex(collect.SpotifyError, f'{expected}.*30 segundos'):
                collect.json_request(collect.API + 'search')

    def test_token_errors_are_explained(self):
        for error, expected in (('invalid_client', 'Client ID'), ('invalid_grant', 'caducado')):
            self.fake.token_reply = (400, dict(error=error))
            with self.assertRaisesRegex(collect.SpotifyError, expected):
                collect.authorize(CLIENT_ID)

    def test_client_id_is_validated_and_other_settings_survive(self):
        for wrong in ('', CLIENT_ID[:-1], CLIENT_ID + '0', 'z' * 32):
            with self.assertRaises(collect.SpotifyError):
                collect.save_client_id(wrong)
        self.assertFalse(self.env.exists())
        self.env.write_text('OTRO=1\nSPOTIFY_CLIENT_ID=antiguo\n')
        collect.save_client_id(CLIENT_ID)
        collect.save_client_id(CLIENT_ID)
        self.assertEqual(self.env.read_text(), f'OTRO=1\nSPOTIFY_CLIENT_ID={CLIENT_ID}\n')

    def test_check_without_setup_says_what_to_do(self):
        with self.assertRaisesRegex(collect.SpotifyError, '--setup'):
            self.run_cli('--check')


if __name__ == '__main__':
    unittest.main()
