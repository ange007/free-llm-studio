"""Tier 2: start the real review-server in-process (no subprocess - the module is already imported by
`conftest.load_review_server`; this just binds its own `Handler` to a loopback port in a background
thread) against fixture state directories, with a tiny local stub standing in for the canvas and the
bridge's own HTTP surface so no real network call ever leaves this process.
"""
import http.server
import importlib.util
import json
import os
import threading
import urllib.request

import pytest

# Not a plain `import conftest` - pytest's own conftest-loading machinery has already registered
# *this* file under the module name "conftest" by the time this runs, so that would silently import
# itself instead of the root-level tests/conftest.py. An explicit, uniquely-named load avoids the
# collision.
_ROOT_CONFTEST_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "conftest.py")
_spec = importlib.util.spec_from_file_location("rig_tests_root_conftest", _ROOT_CONFTEST_PATH)
root_conftest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(root_conftest)

# rig-core-2026-09-29 step 30: the seven panel pages are files now
# (devtools-stacks/review-panel/pages/*.html), not Python string constants - a real request for /,
# /dash, /tasks, /providers, /settings needs PANEL_PAGES pointed at them, the same way PANEL_STATIC
# already points tier-3 at the real panel.js/css (tests/tier3/conftest.py).
REAL_PAGES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                              "devtools-stacks", "review-panel", "pages")


class _StubCanvasHandler(http.server.BaseHTTPRequestHandler):
    """Answers every canvas-shaped request with an empty-but-well-formed body, so review-server's own
    canvas() calls get *something* JSON-shaped back instead of a connection refused. `dash_rooms()`
    (review-server) reads its rooms **exclusively** from `/api/conversations/search` - not from the
    goal-record JSON on disk at all - so a test that wants a room to show up there has to register a
    conversation object here (`conversations.append({...})`), a class-level list every instance of
    this handler shares.
    """
    routes = {}
    conversations = []

    def _answer(self):
        if "/events/count" in self.path:
            body = 0
        elif "search" in self.path and "conversations" in self.path:
            body = {"items": list(self.conversations)}
        elif self.path in self.routes:
            body = self.routes[self.path]
        elif self.path.startswith("/api/conversations/"):
            cid = self.path.split("/")[3].split("?")[0]
            body = next((c for c in self.conversations if c.get("id") == cid), {"tags": {}})
        else:
            body = {"items": []} if "search" in self.path or "conversations" in self.path else {}
        payload = json.dumps(body).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):                                                   # noqa: N802
        self._answer()

    def do_POST(self):                                                  # noqa: N802
        self._answer()

    def log_message(self, *a, **kw):
        pass


@pytest.fixture
def stub_canvas():
    _StubCanvasHandler.routes = {}
    _StubCanvasHandler.conversations = []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _StubCanvasHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, port
    server.shutdown()
    server.server_close()


def add_conversation(cid, execution_status="running", tags=None, created_at="2026-09-27T10:00:00Z",
                     updated_at="2026-09-27T10:05:00Z"):
    """Register one fixture conversation with the stub canvas - the only source `dash_rooms()` reads
    rooms from. Call after `review_server_live` (or `stub_canvas`) is in scope."""
    _StubCanvasHandler.conversations.append({
        "id": cid, "execution_status": execution_status, "tags": tags or {},
        "created_at": created_at, "updated_at": updated_at,
        "agent": {"llm": {"model": ""}}, "stats": {},
    })


@pytest.fixture
def review_server_live(tmp_path, stub_canvas):
    """(base_url, panel_token, rs_module, fixtures_dir) - the real review-server, serving fixtures."""
    stub_server, stub_port = stub_canvas
    rs = root_conftest.load_review_server(tmp_path, env={
        "CANVAS_URL": "http://127.0.0.1:%d" % stub_port,
        "PANEL_PAGES": REAL_PAGES_DIR,
    })
    # `rooms_state()` (review-server) reads `CANVAS_URL` from the *environment at call time*, not at
    # import time (unlike most of this file's other env-derived constants) - the harness's usual
    # "set the env var only for the duration of exec_module()" would leave it unset again by the time
    # a request actually arrives. Kept in the real environment for this fixture's own lifetime instead.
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


def list_project(*names, level="auto-review"):
    """The fixture projects the rig is meant to take: a project nobody LISTED reads `off` to the dispatcher and the panel alike
    (`rigcore.common.projectmode`, audit 2026-10-22 F9), so its tasks are `stopped`, not `queued`. Call it after the review-server fixture has loaded:
    the registry module is the live one, aimed at the test's own store."""
    import rigcore.common.settings as settings
    for name in names:
        settings.list_project(name, level, "tier2")


def get_json(base_url, path, token=None):
    """(status, body) for any status - a 4xx/5xx is still a real, JSON-shaped answer this server
    always gives (`_json(payload, code)`), so it must not raise past this helper the way a bare
    `urlopen` does."""
    import urllib.error
    req = urllib.request.Request(base_url + path)
    if token:
        req.add_header("X-Panel-Token", token)
    try:
        # 30 s, not 10: on 109 two heavy slots at once starve this process, and the first request of a fixture server (a cold
        # `dash_tasks`, `/api/now`) then times out on a machine that is only busy, not wrong (seen on panel-fix5, 2026-10-04).
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))
