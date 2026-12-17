"""Optional public-site favicons. No question, URL path, cookies or API key is sent."""
import base64
import http.client
import ipaddress
import re
import socket
import ssl
from collections import OrderedDict
from time import monotonic
from html.parser import HTMLParser
from threading import BoundedSemaphore, Lock
from urllib.parse import urljoin, urlsplit

MAX_ICON = 64 * 1024
MAX_HTML = 64 * 1024
TIMEOUT = 2.5
_NETWORK_SLOTS = BoundedSemaphore(2)
_CACHE = OrderedDict()
_CACHE_LOCK = Lock()
_CACHE_MAX = 64
_SUCCESS_TTL = 3600
_FAILURE_TTL = 30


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
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag != "link" or len(self.hrefs) >= 8:
            return
        attrs = dict(attrs)
        rel = (attrs.get("rel") or "").lower().split()
        href = attrs.get("href")
        if ("icon" in rel or "apple-touch-icon" in rel) and href:
            self.hrefs.append(href)


def _try_fetch(host, ip, path, limit, **options):
    try:
        return _fetch(host, ip, path, limit, **options)
    except (OSError, ValueError, http.client.HTTPException):
        return b""


def _declared_icon(host, href):
    # An explicitly declared public CDN is permitted, but never forward a URL
    # query, credentials, original question, or a redirect to another host.
    if not href or len(href) > 1024 or not href.isascii() or any(ord(c) < 33 or c == chr(92) for c in href):
        return None
    try:
        parsed = urlsplit(urljoin("https://" + host + "/", href))
        if parsed.scheme != "https" or parsed.port not in (None, 443) or parsed.username or parsed.password:
            return None
        target = public_hostname(parsed.hostname)
        path = parsed.path or "/"
        if not path.startswith("/") or path.startswith("//"):
            return None
        return target, path
    except ValueError:
        return None


def _discover(host):
    ip = _public_address(host)
    parser = _IconLinks()
    parser.feed(_try_fetch(host, ip, "/", MAX_HTML, partial=True).decode("utf-8", errors="replace"))
    candidates = []
    for href in parser.hrefs:
        target = _declared_icon(host, href)
        if target and target not in candidates:
            candidates.append(target)
    # Try at most two declared raster candidates, then conventional fallback.
    candidates = [x for x in candidates if not x[1].lower().endswith(".svg")][:2]
    fallback = (host, "/favicon.ico")
    if fallback not in candidates:
        candidates.append(fallback)
    for target, path in candidates:
        try:
            address = ip if target == host else _public_address(target)
        except (OSError, ValueError):
            continue
        data = _try_fetch(target, address, path, MAX_ICON)
        kind = _image_type(data)
        if kind:
            return "data:" + kind + ";base64," + base64.b64encode(data).decode("ascii")
    return None


def clear_cache():
    with _CACHE_LOCK:
        _CACHE.clear()


def fetch_favicon(host, *, network=True):
    """Read a bounded cache or fetch on demand; transient failures expire."""
    host = public_hostname(host)
    with _CACHE_LOCK:
        cached = _CACHE.get(host)
        if cached and cached[0] > monotonic():
            _CACHE.move_to_end(host)
            return cached[1]
        _CACHE.pop(host, None)
    if not network or not _NETWORK_SLOTS.acquire(blocking=False):
        return None
    try:
        try:
            result = _discover(host)
        except (OSError, ValueError, http.client.HTTPException):
            result = None
        with _CACHE_LOCK:
            _CACHE[host] = (monotonic() + (_SUCCESS_TTL if result else _FAILURE_TTL), result)
            _CACHE.move_to_end(host)
            while len(_CACHE) > _CACHE_MAX:
                _CACHE.popitem(last=False)
        return result
    finally:
        _NETWORK_SLOTS.release()
