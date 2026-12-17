"""Stand in for the Python executable in the offline Harness smoke test."""

import os
import runpy
import socket
import sys
from unittest.mock import patch

import httpx


assert not any(key.endswith("_API_KEY") for key in os.environ)


def dns(host, *args, **kwargs):
    if host == "example.com":
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
    if host == "127.0.0.1":
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 0))]
    raise AssertionError(f"unexpected DNS lookup: {host}")


def handle(_transport, request):
    assert "authorization" not in request.headers and "api-key" not in request.headers
    if request.url.host == "sdk.nimbleway.com":
        return httpx.Response(429, json={"message": "fixture failure"})
    if request.url.host.endswith(".tavily.com"):
        return httpx.Response(200, json={"results": [{
            "url": "https://example.com/",
            "title": "Tavily fixture",
            "content": "Recovered after the Nimble error.",
        }]})
    if request.url.host == "93.184.216.34" and request.headers["host"] == "example.com":
        return httpx.Response(
            200, headers={"content-type": "text/html"},
            stream=httpx.ByteStream(b"<h1>Example Domain</h1>"),
        )
    raise AssertionError(f"unexpected outbound request to {request.url.host}")


with patch.object(httpx.HTTPTransport, "handle_request", handle), patch.object(socket, "getaddrinfo", dns):
    runpy.run_path(sys.argv[-1], run_name="__main__")
