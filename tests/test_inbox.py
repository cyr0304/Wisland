import base64
import hashlib
import json
import threading
import unittest
from urllib.parse import parse_qs, urlsplit
from unittest.mock import MagicMock, patch

import httpx

from wisland.services.inbox_client import InboxItem, fetch_gmail, fetch_imap
from wisland.services.inbox_secrets import protect, unprotect
from wisland.services.gmail_auth import GMAIL_SCOPE, _authorize_code, callback_code, desktop_client


class InboxClientTests(unittest.TestCase):
    def test_imap_fetches_recent_headers_without_marking_read(self):
        header = (b'From: =?utf-8?b?5byg5LiJ?= <a@example.com>\r\n'
                  b'Subject: Test subject\r\nDate: Thu, 01 Jan 2026 10:00:00 +0000\r\n\r\n')
        server = MagicMock()
        server.login.return_value = ('OK', [b''])
        server.select.return_value = ('OK', [b'21'])
        server.response.return_value = ('UIDVALIDITY', [b'456'])
        server.fetch.return_value = ('OK', [
            (b'21 (UID 105 FLAGS () INTERNALDATE "01-Jan-2026 10:00:00 +0000" BODY[HEADER.FIELDS (FROM SUBJECT DATE)] {100}', header), b')'])
        with patch('wisland.services.inbox_client._open_mailbox', return_value=server):
            rows = fetch_imap('qq', 'test@qq.com', 'application-code')
        self.assertEqual(rows, [InboxItem('456:105', 'qq', '张三', 'Test subject', 1767261600.0, True)])
        server.select.assert_called_once_with('INBOX', readonly=True)
        self.assertEqual(server.fetch.call_args.args[0], '2:21')
        self.assertIn('BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)]', server.fetch.call_args.args[1])

    def test_gmail_api_reads_only_inbox_metadata(self):
        def respond(request):
            self.assertEqual(request.headers['Authorization'], 'Bearer fixture')
            if request.url.path.endswith('/messages'):
                self.assertEqual(request.url.params['labelIds'], 'INBOX')
                return httpx.Response(200, json={'messages': [{'id': 'abc'}]})
            self.assertEqual(request.url.params['format'], 'metadata')
            self.assertEqual(set(request.url.params.get_list('metadataHeaders')), {'From', 'Subject'})
            self.assertNotIn('snippet', request.url.params['fields'])
            return httpx.Response(200, json={'id': 'abc', 'internalDate': '1767261600000', 'labelIds': ['UNREAD'],
                                            'payload': {'headers': [{'name': 'From', 'value': 'Sender <s@example.com>'},
                                                                    {'name': 'Subject', 'value': 'Hello'}]}})
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            self.assertEqual(fetch_gmail(client, 'fixture'),
                             [InboxItem('abc', 'gmail', 'Sender', 'Hello', 1767261600.0, True, 'abc')])

    def test_imap_collects_flags_and_uid_after_header_literal(self):
        server = MagicMock()
        server.select.return_value = ('OK', [b'2'])
        server.response.return_value = ('UIDVALIDITY', [b'456'])
        server.fetch.return_value = ('OK', [
            (b'2 (BODY[HEADER.FIELDS (FROM SUBJECT DATE)] {32}', b'From: sender@example.com\r\nSubject: Second\r\n\r\n'),
            b' INTERNALDATE "01-Jan-2026 10:00:00 +0000")', b'2 (UID 107 FLAGS (\\Seen))'])
        with patch('wisland.services.inbox_client._open_mailbox', return_value=server):
            self.assertEqual(fetch_imap('qq', 'test@qq.com', 'application-code'),
                             [InboxItem('456:107', 'qq', 'sender@example.com', 'Second', 1767261600.0, False)])

    def test_imap_uses_configured_http_proxy_with_tls_verification(self):
        with (patch('wisland.services.inbox_client.getproxies', return_value={'https': 'http://127.0.0.1:8080'}),
              patch('wisland.services.inbox_client.proxy_bypass', return_value=False),
              patch('wisland.services.inbox_client._ProxyImap') as via_proxy):
            from ssl import CERT_REQUIRED
            from wisland.services.inbox_client import _open_mailbox

            self.assertIs(_open_mailbox('imap.qq.com'), via_proxy.return_value)
            host, proxy, ssl_context = via_proxy.call_args.args
            self.assertEqual(host, 'imap.qq.com')
            self.assertEqual(proxy.port, 8080)
            self.assertEqual(ssl_context.verify_mode, CERT_REQUIRED)
            self.assertTrue(ssl_context.check_hostname)

    def test_dpapi_round_trip(self):
        raw = b'fixture-application-code'
        protected = protect(raw)
        self.assertNotIn(raw, protected)
        self.assertEqual(unprotect(protected), raw)

    def test_desktop_authorization_rejects_wrong_state(self):
        self.assertEqual(callback_code('/oauth/callback?state=good&code=example', 'good'), 'example')
        self.assertIsNone(callback_code('/oauth/callback?state=bad&code=example', 'good'))
        self.assertIsNone(callback_code('/other?state=good&code=example', 'good'))
        self.assertEqual(GMAIL_SCOPE, 'https://www.googleapis.com/auth/gmail.metadata')
        self.assertEqual(desktop_client(json.dumps({'installed': {
            'client_id': 'test.apps.googleusercontent.com', 'client_secret': 'fake'}})),
            ('test.apps.googleusercontent.com', 'fake'))
        with self.assertRaises(ValueError):
            desktop_client(json.dumps({'web': {'client_id': 'test.apps.googleusercontent.com'}}))

    def test_google_loopback_sends_the_matching_pkce_verifier(self):
        browser = {}

        def open_browser(url):
            fields = {name: values[0] for name, values in parse_qs(urlsplit(url).query).items()}
            browser.update(fields)

            def callback():
                with httpx.Client(trust_env=False, timeout=3) as client:
                    response = client.get(fields['redirect_uri'], params={'state': fields['state'], 'code': 'fixture'})
                    browser['status'] = response.status_code

            browser['thread'] = threading.Thread(target=callback, daemon=True)
            browser['thread'].start()
            return True

        with patch('wisland.services.gmail_auth.webbrowser.open', side_effect=open_browser):
            code, redirect, verifier = _authorize_code('fixture.apps.googleusercontent.com', threading.Event())
        browser['thread'].join(4)
        self.assertEqual(browser['status'], 200)
        self.assertEqual(code, 'fixture')
        self.assertEqual(browser['redirect_uri'], redirect)
        self.assertEqual(browser['scope'], GMAIL_SCOPE)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        self.assertEqual(browser['code_challenge'], challenge)
