"""Optional public-site favicons. No question, URL path, cookies or API key is sent."""
import base64
import http.client
import ipaddress
import re
import socket
import ssl
from functools import lru_cache
from html.parser import HTMLParser
from threading import BoundedSemaphore
from urllib.parse import urljoin, urlsplit

MAX_ICON = 64 * 1024
MAX_HTML = 64 * 1024
TIMEOUT = 2.5
_NETWORK_SLOTS = BoundedSemaphore(2)


def public_hostname(host):
    if not isinstance(host, str) or len(host) > 253:
        raise ValueError("Domínio inválido")
    host = host.lower()
    labels = host.split(".")
    if (len(labels) < 2 or not labels[-1].isalpha()
            or labels[-1] in {"local", "localhost", "internal", "test", "invalid", "onion", "home", "lan"}
            or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels)):
        raise ValueError("Domínio inválido")
    return host


def _public_address(host):
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    ips = list(dict.fromkeys(entry[4][0] for entry in addresses))
    if not ips or any(not ipaddress.ip_address(ip).is_global
                      or ipaddress.ip_address(ip).is_multicast
                      or ipaddress.ip_address(ip).is_reserved for ip in ips):
        raise ValueError("Endereço não público")
    return ips[0]


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, ip):
        super().__init__(host, port=443, timeout=TIMEOUT, context=ssl.create_default_context())
        self._ip = ip

    def connect(self):
        raw = socket.create_connection((self._ip, 443), timeout=TIMEOUT)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def _same_site_path(host, href, base="/"):
    if not href or len(href) > 1024 or not href.isascii() or any(ord(c) < 33 or c == "\\" for c in href):
        return None
    try:
        parsed = urlsplit(urljoin("https://" + host + base, href))
        if (parsed.scheme != "https" or parsed.hostname != host or parsed.port not in (None, 443)
                or parsed.username or parsed.password):
            return None
        # Do not forward tracking parameters or credentials.
        return parsed.path or "/"
    except ValueError:
        return None


def _fetch(host, ip, path, limit, *, partial=False):
    # Only a bounded same-host redirect; never resolve a second destination.
    for _ in range(2):
        connection = _PinnedHTTPS(host, ip)
        try:
            connection.request("GET", path, headers={
                "User-Agent": "AlexIA-Favicon/1.0", "Accept": "image/*,text/html;q=0.5",
                "Accept-Encoding": "identity", "Connection": "close",
            })
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                path = _same_site_path(host, response.getheader("Location"), path)
                if path is None:
                    return b""
                continue
            if response.status != 200:
                return b""
            length = response.getheader("Content-Length")
            if partial:
                # The favicon declaration is usually in the head, even on a large blog.
                return response.read(limit)
            if length is not None and int(length) > limit:
                return b""
            data = response.read(limit + 1)
            return data if len(data) <= limit else b""
        finally:
            connection.close()
    return b""


def _image_type(data):
    if data.startswith(b"\x00\x00\x01\x00"):
        return "image/x-icon"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    return None


class _IconLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.href = None

    def handle_starttag(self, tag, attrs):
        if tag != "link" or self.href is not None:
            return
        attrs = dict(attrs)
        if "icon" in (attrs.get("rel") or "").lower().split():
            self.href = attrs.get("href")


@lru_cache(maxsize=64)
def fetch_favicon(host):
    """A small bounded cache; return None when no safe raster icon is available."""
    host = public_hostname(host)
    if not _NETWORK_SLOTS.acquire(blocking=False):
        return None
    try:
        ip = _public_address(host)
        parser = _IconLinks()
        parser.feed(_fetch(host, ip, "/", MAX_HTML, partial=True).decode("utf-8", errors="replace"))
        path = _same_site_path(host, parser.href)
        data = _fetch(host, ip, path or "/favicon.ico", MAX_ICON)
        kind = _image_type(data)
        if not kind and path and path != "/favicon.ico":
            data = _fetch(host, ip, "/favicon.ico", MAX_ICON)
            kind = _image_type(data)
        if kind:
            return "data:" + kind + ";base64," + base64.b64encode(data).decode("ascii")
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        _NETWORK_SLOTS.release()
    return None
