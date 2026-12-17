import os
import unittest
from unittest.mock import patch

import httpx

from bridge import SEARCH_CHAIN, dispatch


class RuntimeTests(unittest.TestCase):
    def test_keyless_fallback_after_provider_rejection(self):
        self.assertEqual([item[0] if isinstance(item, tuple) else item for item in SEARCH_CHAIN],
                         ["nimble", "tavily", "parallel-mcp"])
        attempted = []

        def respond(_transport, request):
            attempted.append(request.url.host)
            self.assertNotIn("authorization", request.headers)
            self.assertNotIn("api-key", request.headers)
            self.assertNotIn("synthetic-ambient-key", str(request.headers))
            self.assertNotIn(b"synthetic-ambient-key", request.content)
            if len(attempted) == 1:
                self.assertEqual(request.url.host, "sdk.nimbleway.com")
                return httpx.Response(429, json={"message": "fixture failure"})
            self.assertTrue(request.url.host.endswith(".tavily.com"))
            return httpx.Response(200, json={"results": [{
                "url": "https://example.com/",
                "title": "Tavily fixture",
                "content": "Fallback response",
            }]})

        ambient = dict.fromkeys(("NIMBLE_API_KEY", "TAVILY_API_KEY", "PARALLEL_API_KEY"),
                                "synthetic-ambient-key")
        with patch.dict(os.environ, ambient), patch.object(httpx.HTTPTransport, "handle_request", respond):
            reply = dispatch({"method": "search", "query": "example", "limit": 3})
        self.assertEqual(len(attempted), 2)
        self.assertEqual(reply["result"]["sources"][0]["title"], "Tavily fixture")

    def test_fetch_pins_destination_and_keeps_final_status_and_url(self):
        attempted = []

        def respond(_transport, request):
            attempted.append(request.url.path)
            self.assertEqual(request.url.host, "93.184.216.34")
            self.assertEqual(request.extensions["sni_hostname"], "example.com")
            self.assertEqual(request.headers["host"], "example.com")
            self.assertNotIn("cookie", request.headers)
            if request.url.path == "/":
                return httpx.Response(302, headers={"location": "/missing", "set-cookie": "fixture=1"})
            return httpx.Response(404, headers={"content-type": "text/plain"}, stream=httpx.ByteStream(b"Missing"))

        with patch("public_fetch.resolve_public", return_value="93.184.216.34") as resolve:
            with patch.object(httpx.HTTPTransport, "handle_request", respond):
                reply = dispatch({"method": "fetch", "url": "https://example.com/"})
        resolve.assert_called_once_with("example.com")
        self.assertEqual(attempted, ["/", "/missing"])
        self.assertEqual(reply["result"], {
            "url": "https://example.com/missing", "statusCode": 404,
            "body": {"kind": "text", "content": "Missing"}, "truncated": False,
        })

    def test_blocked_destinations_do_not_connect(self):
        for url in ("http://127.0.0.1/", "http://169.254.169.254/", "http://100.100.100.200/",
                    "http://10.0.0.1/", "http://224.0.0.1/", "https://example.com:8443/"):
            with self.subTest(url=url), patch.object(httpx.HTTPTransport, "handle_request") as send:
                self.assertEqual(dispatch({"method": "fetch", "url": url}), {"error": "WEB_BLOCKED_URL"})
                send.assert_not_called()

    def test_cross_origin_redirect_is_blocked_before_contacting_target(self):
        with patch("public_fetch.resolve_public", return_value="93.184.216.34"):
            redirect = httpx.Response(302, headers={"location": "http://127.0.0.1/"})
            with patch.object(httpx.HTTPTransport, "handle_request", return_value=redirect) as send:
                self.assertEqual(dispatch({"method": "fetch", "url": "https://example.com/"}),
                                 {"error": "WEB_REDIRECT_BLOCKED"})
        send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
