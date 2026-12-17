"""A public-only WebRouter extraction backend for the Harness provider."""

import ipaddress
import socket
from contextlib import closing
from urllib.parse import urlsplit

import httpx
from web_router import WebRouterError
from web_router.providers.base import ExtractProvider
from web_router.types import ExtractedDocument, ExtractResponse

MAX_BYTES = 1_000_000
MAX_CHARS = 100_000
MAX_REDIRECTS = 4
REDIRECT_STATUSES = {301, 302, 303, 307, 308}


class FetchError(WebRouterError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def checked_url(value):
    try:
        if not value or len(value) > 8192 or any(ord(char) <= 32 or ord(char) == 127 for char in value):
            raise ValueError
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.hostname or "@" in parts.netloc or "\\" in value:
            raise ValueError
        url = httpx.URL(value).copy_with(fragment=None)
    except (ValueError, httpx.InvalidURL) as exc:
        raise FetchError("WEB_INVALID_URL") from exc
    if url.port not in (None, 443 if url.scheme == "https" else 80):
        raise FetchError("WEB_BLOCKED_URL")
    return url


def resolve_public(host):
    # Supplying the resolved address to HTTPX prevents a second lookup at connect time.
    addresses = [
        ipaddress.IPv4Address(item[4][0])
        for item in socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
    ]
    if not addresses or any(not ip.is_global or ip.is_multicast or ip.is_reserved for ip in addresses):
        raise FetchError("WEB_BLOCKED_URL")
    return str(addresses[0])


def read_document(url, response):
    media_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type in ("text/html", "application/xhtml+xml"):
        kind = "html"
    elif media_type.startswith("text/") or media_type in ("application/json", "application/xml"):
        kind = "text"
    elif not media_type and response.status_code in (204, 304):
        kind = "text"
    else:
        raise FetchError("WEB_UNSUPPORTED_CONTENT_TYPE")
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise FetchError("WEB_UNSUPPORTED_CONTENT_TYPE")
    body = bytearray()
    for chunk in response.iter_raw():
        if len(body) + len(chunk) > MAX_BYTES:
            raise FetchError("WEB_FETCH_TOO_LARGE")
        body.extend(chunk)
    content = body.decode(response.encoding or "utf-8", errors="replace")
    return ExtractedDocument(
        url=str(url),
        content=content[:MAX_CHARS],
        format="html" if kind == "html" else None,
        # WebRouter classifies upstream 4xx/5xx as extraction failures. DSH
        # renders those pages, so report the origin status as backend metadata.
        extra={"kind": kind, "origin_status": response.status_code, "truncated": len(content) > MAX_CHARS},
    )


class PublicFetch(ExtractProvider):
    name = "dsh-public-http"
    supported_formats = frozenset({"html"})
    default_format = "html"

    def _extract(self, request, urls):
        try:
            return self._fetch(urls[0])
        except httpx.TimeoutException as exc:
            raise FetchError("WEB_FETCH_TIMEOUT") from exc

    def _fetch(self, value):
        url = checked_url(value)
        host = url.raw_host.decode("ascii")
        ip = resolve_public(host)
        origin = (url.scheme, host, url.port)
        with httpx.Client(trust_env=False, follow_redirects=False, timeout=8) as client:
            for hop in range(MAX_REDIRECTS + 1):
                # Create the request directly so response cookies never ride along on redirects.
                outbound = httpx.Request(
                    "GET", url.copy_with(host=ip),
                    headers={"Host": host, "Accept-Encoding": "identity", "User-Agent": "dsh-webrouter/0.1"},
                    extensions={"sni_hostname": host},
                )
                with closing(client.send(outbound, stream=True)) as response:
                    if response.status_code not in REDIRECT_STATUSES:
                        doc = read_document(url, response)
                        return ExtractResponse(provider=self.name, documents=[doc])
                    try:
                        url = checked_url(str(url.join(response.headers["location"])))
                    except (KeyError, ValueError, httpx.InvalidURL, FetchError) as exc:
                        raise FetchError("WEB_REDIRECT_BLOCKED") from exc
                    if hop == MAX_REDIRECTS or (url.scheme, url.raw_host.decode("ascii"), url.port) != origin:
                        raise FetchError("WEB_REDIRECT_BLOCKED")

    async def _aextract(self, request, urls):
        raise NotImplementedError("The bridge uses the synchronous WebRouter entry point.")
