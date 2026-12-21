"""Fetch a web page's <title> for the links section."""

import html
import ipaddress
import re
import socket
import urllib.error
import urllib.request
from urllib.parse import urlsplit

TIMEOUT_SECONDS = 5
MAX_BYTES = 512 * 1024  # titles are near the top; don't download whole pages
MAX_TITLE_LENGTH = 300
USER_AGENT = "Mozilla/5.0 (compatible; TitaniaLinkPreview/1.0)"

TITLE_RE = re.compile(rb"<title[^>]*>(.*?)</title\s*>", re.IGNORECASE | re.DOTALL)
OG_TITLE_RE = re.compile(
    rb"""<meta[^>]+property=["']og:title["'][^>]+content=["']([^"']*)["']""", re.IGNORECASE
)
META_CHARSET_RE = re.compile(rb"""<meta[^>]+charset=["']?([\w-]+)""", re.IGNORECASE)


def normalize_url(url: str) -> str:
    """Add https:// when no scheme was typed (e.g. "example.com")."""
    url = url.strip()
    if url and not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url):
        url = "https://" + url
    return url


def _is_public_host(host: str) -> bool:
    """Only fetch public internet addresses, never the server's own network."""
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError):
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global:
            return False
    return True


def _check_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("unsupported URL")
    if not _is_public_host(parts.hostname):
        raise ValueError("not a public host")


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    # Re-check every redirect target, so a public page can't bounce us to a private one
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SafeRedirectHandler)


def _decode(text: bytes, page: bytes, header_charset: str | None) -> str:
    """Decode `text` using the charset from the HTTP header, else the page's <meta>."""
    charset = header_charset
    if not charset:
        m = META_CHARSET_RE.search(page[:4096])
        charset = m.group(1).decode("ascii", "ignore") if m else "utf-8"
    try:
        return text.decode(charset, errors="replace")
    except LookupError:
        return text.decode("utf-8", errors="replace")


def fetch_title(url: str) -> str | None:
    """Return the page's title, or None if it can't be fetched."""
    try:
        _check_url(url)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
        with _opener.open(req, timeout=TIMEOUT_SECONDS) as resp:
            if "html" not in resp.headers.get_content_type():
                return None
            raw = resp.read(MAX_BYTES)
            charset = resp.headers.get_content_charset()
    except (ValueError, OSError, urllib.error.URLError):
        return None

    m = TITLE_RE.search(raw) or OG_TITLE_RE.search(raw)
    if not m:
        return None
    title = html.unescape(_decode(m.group(1), raw, charset))
    title = " ".join(title.split())
    return title[:MAX_TITLE_LENGTH] or None
