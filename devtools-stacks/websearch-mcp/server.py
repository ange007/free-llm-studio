"""Web search and page fetch for the agents, backed by the local SearxNG.

Why a wrapper instead of OpenHands' built-in search: that one takes a Tavily API key,
which is a paid third-party service. SearxNG is self-hosted, needs no key, and
aggregates Google/Bing/DuckDuckGo, so the same capability arrives without an account
or a bill. Exposed over MCP because that is the only search interface the agent
already knows how to use.

Two tools, deliberately: search returns links, and a link is useless to a model that
cannot open it. fetch_page does the opening, and strips the page down to text so the
result is worth its tokens.
"""
import os
import re
import html as html_mod

import requests
from mcp.server.mcpserver import MCPServer

SEARX = os.environ.get("SEARXNG_URL", "http://searxng:8080")
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")
MAX_CHARS = 20000

mcp = MCPServer("websearch")

_DROP = re.compile(
    r"<(script|style|noscript|svg|nav|footer|header|form|aside)\b.*?</\1>",
    re.S | re.I,
)
_TAG = re.compile(r"<[^>]+>")
_BLANK = re.compile(r"\n{3,}")


def _to_text(raw: str) -> str:
    """Reduce HTML to readable text. Crude on purpose: no parser dependency, and the
    agent wants prose, not structure."""
    body = raw
    m = re.search(r"<body\b.*?>(.*)</body>", raw, re.S | re.I)
    if m:
        body = m.group(1)
    body = _DROP.sub(" ", body)
    body = re.sub(r"<(br|/p|/div|/li|/h[1-6]|/tr)\s*/?>", "\n", body, flags=re.I)
    body = re.sub(r"<li\b[^>]*>", "\n- ", body, flags=re.I)
    body = _TAG.sub("", body)
    body = html_mod.unescape(body)
    body = "\n".join(line.strip() for line in body.splitlines())
    return _BLANK.sub("\n\n", body).strip()


@mcp.tool()
def web_search(query: str, count: int = 8, language: str = "") -> dict:
    """Search the web through the local SearxNG instance (Google, Bing, DuckDuckGo).

    Returns up to `count` results, each with title, url, engine and the snippet.
    No API key and no per-request cost, so search freely rather than guessing.
    Set `language` to something like "uk" or "en" to bias results; empty means any.
    Follow up with fetch_page on the URLs that look right — snippets are too short to
    reason from.
    """
    params = {"q": query, "format": "json"}
    if language:
        params["language"] = language
    try:
        r = requests.get(f"{SEARX}/search", params=params,
                         headers={"User-Agent": UA}, timeout=30)
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        return {"query": query, "error": "search failed: %s" % str(e)[:200], "results": []}

    results = []
    for item in (data.get("results") or [])[: max(1, min(count, 25))]:
        results.append({
            "title": (item.get("title") or "").strip(),
            "url": item.get("url"),
            "engine": item.get("engine"),
            "snippet": (item.get("content") or "").strip()[:400],
        })
    return {
        "query": query,
        "count": len(results),
        "engines": sorted({r["engine"] for r in results if r.get("engine")}),
        "results": results,
        "suggestions": (data.get("suggestions") or [])[:5],
    }


@mcp.tool()
def fetch_page(url: str, max_chars: int = MAX_CHARS) -> dict:
    """Fetch a URL and return its readable text, with scripts and chrome stripped.

    Use this on search results before drawing conclusions. Truncates long pages, and
    says so in `truncated`, so a huge page cannot quietly eat the context window.
    """
    if not re.match(r"^https?://", url or ""):
        return {"url": url, "error": "only http(s) URLs are accepted"}
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=30, allow_redirects=True)
    except Exception as e:
        return {"url": url, "error": "fetch failed: %s" % str(e)[:200]}

    ctype = r.headers.get("content-type", "")
    if "html" not in ctype and "text" not in ctype and "json" not in ctype:
        return {"url": r.url, "status": r.status_code, "content_type": ctype,
                "error": "not a text document"}

    text = r.text if "html" not in ctype else _to_text(r.text)
    limit = max(500, min(max_chars, 60000))
    truncated = len(text) > limit
    title = ""
    m = re.search(r"<title\b[^>]*>(.*?)</title>", r.text, re.S | re.I)
    if m:
        title = html_mod.unescape(_TAG.sub("", m.group(1))).strip()[:200]

    return {
        "url": r.url,
        "status": r.status_code,
        "title": title,
        "chars": len(text),
        "truncated": truncated,
        "text": text[:limit],
    }


@mcp.tool()
def search_and_read(query: str, top: int = 3) -> dict:
    """Search, then fetch the first `top` results in one call.

    Saves a round trip when the question is factual and the answer is likely on the
    first page or two. Each entry carries the same fields as fetch_page.
    """
    found = web_search(query, count=max(top, 3))
    pages = []
    for item in (found.get("results") or [])[: max(1, min(top, 5))]:
        page = fetch_page(item["url"], max_chars=8000)
        page["search_title"] = item.get("title")
        pages.append(page)
    return {"query": query, "engines": found.get("engines", []), "pages": pages}


if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=8937)
