"""Manage QQ and Gmail inbox connections without modifying mailbox state."""
from __future__ import annotations

import threading
import time

import httpx
from PySide6 import QtCore

from ..core.bg import run_bg
from . import gmail_auth
from .inbox_client import InboxError, PROVIDER_NAMES, fetch_gmail, fetch_imap, webmail_url
from .inbox_secrets import load_accounts, save_accounts

REFRESH_MS = 60_000


def _message(error):
    if isinstance(error, InboxError):
        return str(error)
    if isinstance(error, httpx.HTTPStatusError) and error.response.status_code == 403:
        return "Gmail 拒绝读取，请确认 Gmail API 已启用且账户已获授权。"
    return "读取邮箱失败，请检查网络和授权后重试。"


class InboxService(QtCore.QObject):
    updated = QtCore.Signal()
    received = QtCore.Signal(str, int)
    received_notice = QtCore.Signal(dict, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._accounts = {}
        self._rows = {}
        self._access = {}
        self._jobs = {}
        self._status = {}
        self._last_refresh = 0.0
        self._active = False
        try:
            self._accounts = load_accounts()
        except (OSError, ValueError):
            self._status = dict.fromkeys(PROVIDER_NAMES, "无法读取本机凭据，请重新连接。")
        self._timer = QtCore.QTimer(self, interval=REFRESH_MS, timeout=self.refresh)

    def start(self):
        self._active = True
        self._timer.start()
        self.refresh()

    def stop(self):
        self._active = False
        self._timer.stop()
        for _, cancel in self._jobs.values():
            cancel.set()
        self._jobs.clear()

    def items(self):
        return sorted((item for rows in self._rows.values() for item in rows), key=lambda item: item.received, reverse=True)

    def account(self, provider):
        return self._accounts.get(provider, {}).get("user", "")

    def notice_url(self, notice):
        if notice.get("kind") != "mail":
            return None
        provider = notice.get("provider")
        account = notice.get("account", "")
        if not provider:
            if notice.get("source") in ("imap", "inbox") or len(self._accounts) != 1:
                return None
            provider = next(iter(self._accounts))
            account = self.account(provider)
        return webmail_url(provider, account, notice.get("message_id", ""))

    def has_account(self):
        return bool(self._accounts)

    def status(self, provider):
        return self._status.get(provider, "已保存，等待读取" if self.account(provider) else "未连接")

    def connecting(self, provider):
        return provider in self._jobs and self._jobs[provider][0] == "connect"

    def refresh_if_due(self):
        if time.monotonic() - self._last_refresh >= REFRESH_MS / 1000:
            self.refresh()

    def refresh(self):
        if not self._active:
            return
        self._last_refresh = time.monotonic()
        for provider, account in self._accounts.items():
            if provider in self._jobs:
                continue
            access = self._access.get(provider)
            self._start(provider, "refresh", lambda _, p=provider, a=account, t=access: self._fetch(p, a, t))

    def connect_password(self, provider, user, password):
        user = user.strip()
        password = "".join(password.split())
        local, _, domain = user.partition("@")
        valid_address = (user.isascii() and user.isprintable() and local and domain and "@" not in domain
                         and not any(char.isspace() for char in user))
        if provider not in PROVIDER_NAMES or not valid_address or not (password.isascii() and password.isalnum()):
            self._status[provider] = "请输入完整的邮箱地址和客户端授权码。"
            self.updated.emit()
            return
        account = {"user": user, "password": password, "method": "imap"}

        def connect(_):
            return account, fetch_imap(provider, user, password), None

        self._start(provider, "connect", connect, "正在验证邮箱…")

    def connect_google(self, client_id, client_secret):
        self._start("gmail", "connect", lambda stop: gmail_auth.authorize(client_id, client_secret, stop),
                    "请在浏览器中授权 Google 邮箱…")

    def cancel_connection(self, provider):
        if self.connecting(provider):
            _, cancelled = self._jobs.pop(provider)
            cancelled.set()
            self._status[provider] = "连接已取消"
            self.updated.emit()

    def disconnect(self, provider):
        accounts = {name: account for name, account in self._accounts.items() if name != provider}
        if not self._save(provider, accounts):
            return
        job = self._jobs.pop(provider, None)
        if job is not None:
            job[1].set()
        self._rows.pop(provider, None)
        self._access.pop(provider, None)
        self._status[provider] = "未连接"
        self.updated.emit()

    def _start(self, provider, kind, work, status=None):
        if not self._active or self.connecting(provider):
            return
        previous = self._jobs.get(provider)
        if previous is not None:
            previous[1].set()
        cancel = threading.Event()
        self._jobs[provider] = kind, cancel
        if status:
            self._status[provider] = status
            self.updated.emit()
        run_bg(work, cancel, on_done=lambda value: self._done(provider, kind, cancel, value),
               on_error=lambda error: self._failed(provider, cancel, error))

    @staticmethod
    def _fetch(provider, account, access):
        if account["method"] == "imap":
            return account, fetch_imap(provider, account["user"], account["password"]), None
        with httpx.Client(timeout=12.0, follow_redirects=False) as client:
            if access is None or access[1] <= time.monotonic():
                access = gmail_auth.refresh_access(client, account)
                return account, fetch_gmail(client, access[0]), access
            try:
                rows = fetch_gmail(client, access[0])
            except httpx.HTTPStatusError as error:
                if error.response.status_code != 401:
                    raise
                access = gmail_auth.refresh_access(client, account)
                rows = fetch_gmail(client, access[0])
        return account, rows, access

    def _save(self, provider, accounts):
        try:
            save_accounts(accounts)
        except (OSError, ValueError):
            self._status[provider] = "无法加密保存邮箱凭据。"
            self.updated.emit()
            return False
        self._accounts = accounts
        return True

    def _finish_job(self, provider, cancel):
        job = self._jobs.get(provider)
        if job is None or job[1] is not cancel:
            return False
        del self._jobs[provider]
        return True

    def _done(self, provider, kind, cancel, result):
        if not self._finish_job(provider, cancel):
            return
        account, rows, access = result
        if kind == "connect" and not self._save(provider, {**self._accounts, provider: account}):
            return
        previous = self._rows.get(provider)
        self._rows[provider] = rows
        self._access[provider] = access
        self._status[provider] = f"已同步 {len(rows)} 封 · {time.strftime('%H:%M')}"
        self.updated.emit()
        if kind == "refresh" and previous is not None:
            seen = {item.key for item in previous}
            newest = max((item.received for item in previous), default=0)
            new_rows = [item for item in rows if item.unread and item.key not in seen and item.received >= newest]
            if new_rows:
                count = len(new_rows)
                notice = {"kind": "mail", "name": PROVIDER_NAMES[provider], "source": "inbox",
                          "time": time.time(), "provider": provider, "account": account["user"]}
                if count == 1 and new_rows[0].web_message_id:
                    notice["message_id"] = new_rows[0].web_message_id
                self.received.emit(provider, count)
                self.received_notice.emit(notice, count)

    def _failed(self, provider, cancel, error):
        if self._finish_job(provider, cancel):
            self._status[provider] = _message(error)
            self.updated.emit()
