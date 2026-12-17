"""Single-request bridge for the profile-owned Python runtime."""

import json
import sys
from importlib.metadata import PackageNotFoundError, version
from urllib.parse import urlsplit


SEARCH_CHAIN = (
    ("nimble", {"allow_keyless": True}),
    ("tavily", {"allow_keyless": True}),
    "parallel-mcp",
)


def search(router, query, limit):
    response = router.search(query, max_results=limit + 1, timeout=21, data_apis=False)
    sources = []
    for result in response.results:
        try:
            url = urlsplit(result.url)
            if url.scheme not in ("http", "https") or not url.hostname or "@" in url.netloc:
                continue
        except ValueError:
            continue
        if len(result.url) > 8192:
            continue
        source = {"url": result.url}
        if result.title:
            source["title"] = result.title[:500]
        if result.description:
            source["snippet"] = result.description[:500]
        if result.published_date:
            source["publishedAt"] = result.published_date[:80]
        sources.append(source)
    return {"sources": sources[:limit], "truncated": len(sources) > limit}


def dispatch(request):
    try:
        if version("webrouter") != "0.19.0":
            return {"error": "WEBROUTER_RUNTIME_UNAVAILABLE"}
    except PackageNotFoundError:
        return {"error": "WEBROUTER_RUNTIME_UNAVAILABLE"}

    from pathlib import Path

    # Python isolated mode excludes the working directory and script directory.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from web_router import DeadlineExceededError, WebRouter
    from public_fetch import PublicFetch, FetchError, checked_url

    with WebRouter(use_environment=False, provider_config={"auto": {"chain": SEARCH_CHAIN}}) as router:
        if request["method"] == "search":
            return {"result": search(router, request["query"], request["limit"])}
        try:
            doc, = router.extract(
                str(checked_url(request["url"])), provider=PublicFetch(), timeout=21, data_apis=False
            ).documents
        except DeadlineExceededError:
            return {"error": "WEB_FETCH_TIMEOUT"}
        except FetchError as exc:
            return {"error": exc.code}
        return {"result": {
            "url": doc.url,
            "statusCode": doc.extra["origin_status"],
            "body": {"kind": doc.extra["kind"], "content": doc.content},
            "truncated": doc.extra["truncated"],
        }}


def main():
    try:
        request = json.loads(sys.stdin.buffer.read(262_145))
        output = dispatch(request)
    except Exception:
        output = {"error": "WEB_PROVIDER_ERROR"}
    print(json.dumps(output, ensure_ascii=True))


if __name__ == "__main__":
    main()
