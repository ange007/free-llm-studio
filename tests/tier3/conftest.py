"""Tier 3: rendering, local, headless browser (Playwright), against the tier-2 server (real
review-server, fixture-backed, stub canvas) - reusing tests/tier2/conftest.py's fixtures rather than
duplicating the HTTP harness, with `PANEL_STATIC` pointed at the real panel.js/css so the browser gets
the actual client code, not an empty directory.
"""
import importlib.util
import os
import threading

import http.server
import pytest

_TIER2_CONFTEST_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                    "tier2", "conftest.py")
_spec = importlib.util.spec_from_file_location("rig_tests_tier2_conftest", _TIER2_CONFTEST_PATH)
tier2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tier2)

REAL_STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                               "devtools-stacks", "review-panel")
# rig-core-2026-09-29 step 30: the pages are files now too - the headless browser has to load the
# real markup, not a FileNotFoundError from the default /usr/local/share/... path.
REAL_PAGES_DIR = os.path.join(REAL_STATIC_DIR, "pages")

stub_canvas = tier2.stub_canvas
add_conversation = tier2.add_conversation
get_json = tier2.get_json

READY_TIMEOUT_MS = 20000   # one bounded wait per page load: the element the test reads next, not "the network went quiet"


def goto_ready(page, url, ready="nav.topbar", timeout=READY_TIMEOUT_MS):
    """Open `url` and return once `ready` (a selector) is visible.

    Replaces `wait_until="networkidle"`: network idle needs 500 ms with no request at all, which a loaded host (the full run on CT 109) or any
    page that polls never gives inside the timeout, and a different test failed in each run. The page is taken at `domcontentloaded`, then
    the one element the caller reads next is awaited - a wait that ends the moment the thing is there, and says which thing when it is not.
    """
    from playwright.sync_api import expect
    page.goto(url, wait_until="domcontentloaded", timeout=timeout)
    expect(page.locator(ready).first).to_be_visible(timeout=timeout)


@pytest.fixture
def review_server_live(tmp_path, stub_canvas):
    stub_server, stub_port = stub_canvas
    rs = tier2.root_conftest.load_review_server(tmp_path, env={
        "CANVAS_URL": "http://127.0.0.1:%d" % stub_port,
        "PANEL_STATIC": REAL_STATIC_DIR,
        "PANEL_PAGES": REAL_PAGES_DIR,
    })
    prev_canvas_url = os.environ.get("CANVAS_URL")
    os.environ["CANVAS_URL"] = "http://127.0.0.1:%d" % stub_port
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), rs.Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    token = rs.panel_token()
    base_url = "http://127.0.0.1:%d" % port
    try:
        yield base_url, token, rs, tmp_path
    finally:
        server.shutdown()
        server.server_close()
        if prev_canvas_url is None:
            os.environ.pop("CANVAS_URL", None)
        else:
            os.environ["CANVAS_URL"] = prev_canvas_url


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture(params=[(1440, 900), (390, 844)], ids=["desktop", "mobile"])
def page(browser, request):
    width, height = request.param
    context = browser.new_context(viewport={"width": width, "height": height})
    pg = context.new_page()
    yield pg
    context.close()
