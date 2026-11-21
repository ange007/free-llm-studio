"""`rigcore.demo_probe` - does a built demo's page load its files?

A demo that builds and starts is not yet a demo that works: a page may reference a script, a stylesheet, an image or an
import-map target the build never put in the served directory (task rig-preview-2026-11-19, a 404 behind an `up`).
`find_missing` fetches the entry page and the html pages it links to (one level), collects the same-origin files those
pages load - `script src`, `link href`, `img src` and import-map targets - fetches each and returns the ones that
answered 4xx/5xx, each with its status and the page that referenced it.

Never fetched: another origin, `data:`/`mailto:`/`javascript:` and every non-http(s) reference. Bounded by
`budgets.DEMO_PROBE_PAGES_MAX`, `budgets.DEMO_PROBE_ASSETS_MAX` and `waits.DEMO_PROBE_TIMEOUT_S`. A page or file that does
not answer is no finding (logged): an unreadable probe never fails a preview. A reference the page makes only from
script code is not seen; there is no browser here. Standard library parser, no I/O of its own beyond the default fetcher.
"""
import json
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urldefrag

import requests

import rigcore.common.budgets as _budgets
import rigcore.common.waits as _waits
from rigcore import common as _common

MAX_BODY = 1 << 20                       # a page body is read up to this many bytes; a file's body is never read
PAGE_EXTENSIONS = (".html", ".htm")
LINK_RELS_SKIPPED = {"preconnect", "dns-prefetch", "canonical", "alternate", "author", "license", "help", "search", "next", "prev"}


class _Refs(HTMLParser):
    """The references of one html page: `files` (scripts, styles, images, import-map targets) and `pages` (html links)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.files, self.pages = [], []
        self._importmap = None

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "script":
            if a.get("src"):
                self.files.append(a["src"])
            elif a.get("type", "").strip().lower() == "importmap":
                self._importmap = []
        elif tag == "link":
            rels = set(a.get("rel", "").lower().split())
            if a.get("href") and not (rels & LINK_RELS_SKIPPED):
                self.files.append(a["href"])
        elif tag == "img":
            if a.get("src"):
                self.files.append(a["src"])
        elif tag == "a":
            href = a.get("href", "")
            if urldefrag(href)[0].split("?")[0].lower().endswith(PAGE_EXTENSIONS):
                self.pages.append(href)

    def handle_data(self, data):
        if self._importmap is not None:
            self._importmap.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._importmap is not None:
            self.files.extend(_importmap_targets("".join(self._importmap)))
            self._importmap = None


def _importmap_targets(text):
    """Every target of an import map (`imports` and each scope's), or nothing if the JSON is not one."""
    try:
        doc = json.loads(text)
    except ValueError:
        return []
    found = []

    def take(table):
        if isinstance(table, dict):
            found.extend(v for v in table.values() if isinstance(v, str))
    if isinstance(doc, dict):
        take(doc.get("imports"))
        scopes = doc.get("scopes")
        for table in (scopes.values() if isinstance(scopes, dict) else ()):
            take(table)
    return found


def _same_origin_url(base, ref):
    """The absolute http(s) URL of `ref` seen from `base` when it is on the origin of `base`, else ""."""
    ref = (ref or "").strip()
    if not ref:
        return ""
    full = urldefrag(urljoin(base, ref))[0]
    here, there = urlsplit(base), urlsplit(full)
    if there.scheme not in ("http", "https") or (there.scheme, there.netloc) != (here.scheme, here.netloc):
        return ""
    return full


def default_fetch(url):
    """(status, text) of a GET; text is the body of an html answer (capped), "" for any other. Raises when nothing answers."""
    resp = requests.get(url, timeout=_waits.DEMO_PROBE_TIMEOUT_S, stream=True)
    try:
        status = int(resp.status_code)
        ctype = str(getattr(resp, "headers", {}).get("content-type", "") or "").lower()
        text = ""
        if status < 400 and "html" in ctype:
            text = (resp.raw.read(MAX_BODY, decode_content=True) or b"").decode(resp.encoding or "utf-8", "replace")
        return status, text
    finally:
        close = getattr(resp, "close", None)
        if close:
            close()


def _demo_path(url):
    parts = urlsplit(url)
    return parts.path + ("?" + parts.query if parts.query else "") or "/"


def find_missing(entry_url, fetch=None, max_pages=None, max_assets=None, total_s=None, clock=None):
    """The same-origin files the demo's pages load that answered 4xx/5xx: [{"url", "file", "status", "page"}], in the order found.

    `fetch(url) -> (status, text)` is `default_fetch` unless given (a test's fake). An entry page that does not answer or is not
    html (an API) gives []; so does any exception: the probe is a reading, never a reason to fail. The whole probe stops after
    `total_s` (default `waits.DEMO_PROBE_TOTAL_S`, read on `clock`, default `time.monotonic`) and returns what it found by then."""
    fetch = fetch or default_fetch
    max_pages = _budgets.DEMO_PROBE_PAGES_MAX if max_pages is None else max_pages
    max_assets = _budgets.DEMO_PROBE_ASSETS_MAX if max_assets is None else max_assets
    try:
        found = []
        _find(entry_url, fetch, max_pages, max_assets, found, _over(total_s, clock))
        return found
    except Exception as e:                                       # noqa: BLE001
        _common.log("demo-probe:", "%s: not read (%s)" % (entry_url, type(e).__name__))
        return []


def _demo_read(fetch, url):
    try:
        status, text = fetch(url)
        return int(status), str(text or "")
    except Exception as e:                                       # noqa: BLE001
        _common.log("demo-probe:", "%s: no answer (%s)" % (url, type(e).__name__))
        return None, ""


def _over(total_s, clock):
    """A function that says whether the probe's total time is spent."""
    clock = clock or time.monotonic
    end = clock() + (_waits.DEMO_PROBE_TOTAL_S if total_s is None else total_s)
    return lambda: clock() >= end


def _find(entry_url, fetch, max_pages, max_assets, missing, over):
    status, text = _demo_read(fetch, entry_url)
    if status is None or status >= 400 or "<" not in text or max_pages < 1:
        return
    entry = _Refs()
    entry.feed(text)
    seen = {urldefrag(entry_url)[0]}
    sources = [(entry_url, entry.files)]             # (page, the files it loads), the entry page first
    linked = 0
    for ref in entry.pages:                          # one level of html pages: each is fetched and read for its own files
        url = _same_origin_url(entry_url, ref)
        if over():
            break
        if not url or url in seen or linked >= max_pages - 1:
            continue
        seen.add(url)
        linked += 1
        status, body = _demo_read(fetch, url)
        if status is None:
            continue
        if status >= 400:
            missing.append({"url": url, "file": _demo_path(url), "status": status, "page": _demo_path(entry_url)})
            continue
        sub = _Refs()
        sub.feed(body)
        sources.append((url, sub.files))
    fetched = 0
    for page_url, files in sources:
        for ref in files:
            url = _same_origin_url(page_url, ref)
            if not url or url in seen:
                continue
            if fetched >= max_assets or over():
                return
            seen.add(url)
            fetched += 1
            status, _ = _demo_read(fetch, url)
            if status is not None and status >= 400:
                missing.append({"url": url, "file": _demo_path(url), "status": status, "page": _demo_path(page_url)})
    return
