"""Google desktop authorization using PKCE and a loopback callback."""
from __future__ import annotations

import base64
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import secrets
import threading
import time
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

import httpx

from .inbox_client import GMAIL_URL, InboxError, fetch_gmail

GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.metadata"
AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
CALLBACK_PATH = "/oauth/callback"


def desktop_client(text: str) -> tuple[str, str]:
    try:
        installed = json.loads(text)["installed"]
        client_id = installed["client_id"]
        client_secret = installed.get("client_secret", "")
        if not isinstance(client_id, str) or not client_id.endswith(".apps.googleusercontent.com"):
            raise ValueError
        if not isinstance(client_secret, str):
            raise ValueError
        return client_id, client_secret
    except (KeyError, TypeError, AttributeError, ValueError) as error:
        raise ValueError("请选择 Google Cloud 下载的桌面应用 OAuth 客户端 JSON。") from error


def _callback_params(path: str, expected_state: str):
    uri = urlsplit(path)
    fields = parse_qs(uri.query)
    states = fields.get("state", [])
    if uri.path == CALLBACK_PATH and len(states) == 1 and secrets.compare_digest(states[0].encode(), expected_state.encode()):
        return fields
    return {}


def callback_code(path: str, expected_state: str) -> str | None:
    codes = _callback_params(path, expected_state).get("code", [])
    return codes[0] if len(codes) == 1 else None


def _authorize_code(client_id, stop: threading.Event) -> tuple[str, str, str]:
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
    callback = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            code = callback_code(self.path, state)
            denied = bool(_callback_params(self.path, state).get("error"))
            if code or denied:
                callback.update(code=code, denied=denied)
                self.send_response(200)
                line = "已收到 Google 授权结果，可以返回 Wisland。"
            else:
                self.send_response(404)
                line = "Wisland 授权回调地址无效。"
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(line.encode("utf-8"))

        def log_message(self, *_):
            pass

    class CallbackServer(HTTPServer):
        def get_request(self):
            conn, address = super().get_request()
            conn.settimeout(2)
            return conn, address

        def handle_error(self, *_):
            pass

    with CallbackServer(("127.0.0.1", 0), Handler) as server:
        redirect = f"http://127.0.0.1:{server.server_port}{CALLBACK_PATH}"
        query = urlencode({"client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": GMAIL_SCOPE,
                           "access_type": "offline", "prompt": "consent select_account", "state": state,
                           "code_challenge": challenge, "code_challenge_method": "S256"})
        if stop.is_set():
            raise InboxError("Google 授权已取消。")
        if not webbrowser.open(f"{AUTHORIZE_URL}?{query}"):
            raise InboxError("无法打开系统浏览器进行 Google 授权。")
        server.timeout = 0.25
        deadline = time.monotonic() + 240
        while not callback and not stop.is_set() and time.monotonic() < deadline:
            server.handle_request()
    if stop.is_set() or callback.get("denied"):
        raise InboxError("Google 授权已取消。")
    if not callback.get("code"):
        raise InboxError("Google 授权超时，请重新连接。")
    return callback["code"], redirect, verifier


def _token(client, account, **fields):
    payload = {"client_id": account["client_id"], **fields}
    if account.get("client_secret"):
        payload["client_secret"] = account["client_secret"]
    response = client.post(TOKEN_URL, data=payload)
    if response.status_code in (400, 401, 403):
        raise InboxError("Google 授权已失效或被拒绝，请在邮箱设置中重新连接。")
    response.raise_for_status()
    result = response.json()
    if not result.get("access_token"):
        raise InboxError("Google 未返回邮箱访问令牌。")
    if "scope" in result and GMAIL_SCOPE not in result["scope"].split():
        raise InboxError("需要授予 Gmail 邮件元数据读取权限。")
    return result


def expires_at(token: dict) -> float:
    return time.monotonic() + max(0, int(token.get("expires_in", 3600)) - 60)


def refresh_access(client, account):
    token = _token(client, account, grant_type="refresh_token", refresh_token=account["refresh_token"])
    return token["access_token"], expires_at(token)


def authorize(client_id, client_secret, stop: threading.Event):
    code, redirect, verifier = _authorize_code(client_id, stop)
    account = {"method": "google", "client_id": client_id, "client_secret": client_secret}
    with httpx.Client(timeout=12.0, follow_redirects=False) as client:
        token = _token(client, account, grant_type="authorization_code", code=code, redirect_uri=redirect,
                       code_verifier=verifier)
        if not token.get("refresh_token"):
            raise InboxError("Google 未授予后台读取权限，请重新连接。")
        access = token["access_token"]
        profile = client.get(f"{GMAIL_URL}/profile", headers={"Authorization": f"Bearer {access}"},
                             params={"fields": "emailAddress"})
        profile.raise_for_status()
        user = profile.json().get("emailAddress")
        if not user or "@" not in user:
            raise InboxError("无法识别 Google 邮箱地址。")
        account.update(user=user, refresh_token=token["refresh_token"])
        return account, fetch_gmail(client, access), (access, expires_at(token))
