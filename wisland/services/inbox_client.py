"""Read recent inbox headers through provider-specific authenticated connections."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from base64 import b64encode
from dataclasses import dataclass
from datetime import timezone
from email import policy
from email.header import decode_header, make_header
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime
import http.client
import imaplib
import re
import socket
import ssl
from urllib.parse import quote, unquote, urlencode, urlsplit
from urllib.request import getproxies, proxy_bypass

import httpx

PROVIDER_NAMES = {"qq": "QQ 邮箱", "gmail": "Gmail"}
IMAP_HOSTS = {"qq": "imap.qq.com", "gmail": "imap.gmail.com"}
WEB_INBOX = {"qq": "https://mail.qq.com/", "gmail": "https://mail.google.com/mail/u/0/#inbox",
             "163": "https://mail.163.com/"}
GMAIL_URL = "https://gmail.googleapis.com/gmail/v1/users/me"
INBOX_LIMIT = 20

_GMAIL_MESSAGE_ID = re.compile(r"[0-9a-fA-F]{1,16}")
_MAIL_ACCOUNT = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+")
_IMAP_PROVIDERS = {host: provider for provider, host in IMAP_HOSTS.items()}
_IMAP_PROVIDERS["imap.163.com"] = "163"
_MAIL_DOMAINS = {"gmail.com": "gmail", "googlemail.com": "gmail",
                 "qq.com": "qq", "foxmail.com": "qq", "163.com": "163"}


def imap_webmail_provider(account: str, host: str = "") -> str | None:
    if host:
        return _IMAP_PROVIDERS.get(host.strip().lower().rstrip("."))
    return _MAIL_DOMAINS.get(account.strip().rpartition("@")[2].lower())


def webmail_url(provider: str, account: str = "", message_id: str = "") -> str | None:
    """Build a browser destination only from known providers and Gmail metadata."""
    if provider != "gmail":
        return WEB_INBOX.get(provider)
    if not _MAIL_ACCOUNT.fullmatch(account):
        return WEB_INBOX["gmail"]
    fragment = f"all/{message_id}" if _GMAIL_MESSAGE_ID.fullmatch(message_id) else "inbox"
    query = urlencode({"authuser": account})
    return f"https://mail.google.com/mail/u/?{query}#{fragment}"


class InboxError(RuntimeError):
    pass


class _ProxyImap(imaplib.IMAP4_SSL):
    def __init__(self, host, proxy, context):
        self.proxy = proxy
        super().__init__(host, 993, ssl_context=context, timeout=12)

    def _create_socket(self, timeout):
        sock = socket.create_connection((self.proxy.hostname, self.proxy.port or 80), timeout)
        try:
            target = f"{self.host}:{self.port}"
            lines = [f"CONNECT {target} HTTP/1.1", f"Host: {target}"]
            if self.proxy.username is not None:
                user = unquote(self.proxy.username)
                password = unquote(self.proxy.password or "")
                token = b64encode(f"{user}:{password}".encode()).decode("ascii")
                lines.append(f"Proxy-Authorization: Basic {token}")
            sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("ascii"))
            response = http.client.HTTPResponse(sock, method="CONNECT")
            try:
                response.begin()
                if response.status != 200:
                    raise OSError("Proxy refused the IMAP tunnel")
            finally:
                response.close()
            return self.ssl_context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


def _open_mailbox(host):
    context = ssl.create_default_context()
    proxies = getproxies()
    address = proxies.get("https") or proxies.get("all") or proxies.get("http") or ""
    if address and not proxy_bypass(host):
        try:
            proxy = urlsplit(address if "://" in address else f"http://{address}")
            if proxy.scheme == "http" and proxy.hostname:
                return _ProxyImap(host, proxy, context)
        except (OSError, ValueError, http.client.HTTPException, imaplib.IMAP4.error):
            pass
    return imaplib.IMAP4_SSL(host, 993, ssl_context=context, timeout=12)


@dataclass(frozen=True)
class InboxItem:
    key: str
    provider: str
    sender: str
    subject: str
    received: float
    unread: bool
    web_message_id: str = ""


def _text(value):
    try:
        value = str(make_header(decode_header(str(value or ""))))
    except (LookupError, ValueError, UnicodeError):
        value = str(value or "")
    return " ".join(value.split())[:350]


def _sender(value):
    name, address = parseaddr(_text(value))
    return name or address or _text(value) or "未知发件人"


def _time(value):
    try:
        date = parsedate_to_datetime(value or "")
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return date.timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return 0.0


def _imap_rows(data, validity, provider):
    fragments = {}
    headers = {}
    sequence = None
    for part in data:
        info, raw = part if isinstance(part, tuple) else (part, None)
        if not isinstance(info, bytes):
            continue
        start = re.match(rb"^(\d+) (?:FETCH )?\(", info)
        if start is not None:
            sequence = start[1]
        if sequence is None:
            continue
        fragments.setdefault(sequence, []).append(info)
        if raw is not None:
            headers[sequence] = raw

    rows = []
    for sequence, raw in headers.items():
        info = b" ".join(fragments[sequence])
        uid = re.search(rb"\bUID (\d+)", info)
        if uid is None:
            continue
        header = BytesParser(policy=policy.default).parsebytes(raw, headersonly=True)
        stamp = re.search(rb'\bINTERNALDATE "([^"]+)"', info)
        date = stamp[1].decode("ascii", "replace") if stamp else header.get("Date")
        flags = {flag.lower() for flag in imaplib.ParseFlags(info)}
        message_id = ""
        if provider == "gmail":
            gmail_id = re.search(rb"\bX-GM-MSGID (\d{1,20})\b", info)
            if gmail_id and 0 < (number := int(gmail_id[1])) < 2**64:
                message_id = f"{number:x}"
        rows.append(InboxItem(f"{validity}:{uid[1].decode()}", provider, _sender(header.get("From")),
                              _text(header.get("Subject")) or "（无主题）", _time(date), b"\\seen" not in flags,
                              message_id))
    return rows


def fetch_imap(provider: str, user: str, password: str) -> list[InboxItem]:
    try:
        mailbox = _open_mailbox(IMAP_HOSTS[provider])
        try:
            try:
                mailbox.login(user, password)
            except imaplib.IMAP4.abort:
                raise
            except imaplib.IMAP4.error:
                raise InboxError("邮箱拒绝登录，请检查地址、授权码和 IMAP 设置。") from None
            status, count = mailbox.select("INBOX", readonly=True)
            if status != "OK":
                raise InboxError("无法打开收件箱，请确认邮箱已开启 IMAP。")
            count = int(count[0] or 0)
            if not count:
                return []
            _, identifiers = mailbox.response("UIDVALIDITY")
            validity = (identifiers[0] or b"0").decode("ascii", "replace") if identifiers else "0"
            fields = "UID FLAGS INTERNALDATE BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)]"
            if provider == "gmail" and "X-GM-EXT-1" in mailbox.capabilities:
                fields = "X-GM-MSGID " + fields
            status, data = mailbox.fetch(f"{max(1, count - INBOX_LIMIT + 1)}:{count}", f"({fields})")
            if status != "OK":
                raise InboxError("无法读取收件箱邮件头。")
            return _imap_rows(data, validity, provider)
        finally:
            try:
                mailbox.logout()
            except (OSError, imaplib.IMAP4.error):
                pass
    except (OSError, imaplib.IMAP4.error) as error:
        raise InboxError("无法连接邮箱服务器，请检查网络后重试。") from error


def fetch_gmail(client: httpx.Client, token: str) -> list[InboxItem]:
    headers = {"Authorization": f"Bearer {token}"}
    response = client.get(f"{GMAIL_URL}/messages", headers=headers,
                          params={"labelIds": "INBOX", "maxResults": INBOX_LIMIT, "fields": "messages(id)"})
    response.raise_for_status()
    ids = [item["id"] for item in response.json().get("messages", [])][:INBOX_LIMIT]

    def read(item_id):
        result = client.get(f"{GMAIL_URL}/messages/{quote(item_id, safe='')}", headers=headers,
                            params={"format": "metadata", "metadataHeaders": ["From", "Subject"],
                                    "fields": "id,internalDate,labelIds,payload(headers)"})
        if result.status_code == 404:
            return None
        result.raise_for_status()
        obj = result.json()
        fields = {header["name"].lower(): header["value"] for header in obj.get("payload", {}).get("headers", [])}
        message_id = item_id if _GMAIL_MESSAGE_ID.fullmatch(item_id) else ""
        return InboxItem(item_id, "gmail", _sender(fields.get("from")), _text(fields.get("subject")) or "（无主题）",
                         float(obj.get("internalDate") or 0) / 1000, "UNREAD" in obj.get("labelIds", []), message_id)

    with ThreadPoolExecutor(max_workers=5) as pool:
        return [row for row in pool.map(read, ids) if row is not None]
