"""A raw HTTP call to the canvas goes through `rigcore.canvas.request` (or `oh_get`/`oh_post`/`oh_patch`), the one declared client.

What is counted (ast, not a regex over lines): in `devtools-stacks/rig-core/rigcore/**/*.py` (except `canvas.py`, the client itself) and
`devtools-stacks/studio-bridge/*.py`, every CALL expression that is `requests.<get|post|put|patch|delete>(...)`, `urllib.request.Request(...)`
or `urllib.request.urlopen(...)` and whose own source text (arguments included, across lines) contains one of `api_base()`, `oh_base()`,
`.CANVAS`, `CANVAS_URL`, `/api/conversations`, `/conversations/` - that is, the URL is built from the canvas address on the same statement.
`tests/raw-canvas-http-ratchet.json` holds the ceiling (`max`), which only falls; the second test holds it equal to the count.

Out of scope on purpose, not counted: `host-scripts/*` (standalone scripts - room_keys.py, the review server, canvas-watch - that run without
rigcore and keep their own stdlib clients), and the panel/Telegram/litellm/serverkit calls (other services). `audit/canvasapi.py::call` is a generic
urllib helper that takes an already built URL (the audit's own `CANVAS`/`PANEL` constants, not the backend address) from many callers; its URL
is a variable, so it is not counted, and it stays until the audit takes its base from `rigcore.common.backend`.
"""
import ast
import json
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STACKS = os.path.join(REPO, "devtools-stacks")
RATCHET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "raw-canvas-http-ratchet.json")
VERBS = ("get", "post", "put", "patch", "delete")
MARKERS = ("api_base()", "oh_base()", ".CANVAS", "CANVAS_URL", "/api/conversations", "/conversations/")


def _sources():
    rigcore = os.path.join(STACKS, "rig-core", "rigcore")
    for dirpath, _dirs, files in os.walk(rigcore):
        for name in sorted(files):
            if name.endswith(".py") and not (name == "canvas.py" and dirpath == rigcore):
                yield os.path.join(dirpath, name)
    bridge = os.path.join(STACKS, "studio-bridge")
    for name in sorted(os.listdir(bridge)):
        if name.endswith(".py"):
            yield os.path.join(bridge, name)


def _dotted(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def raw_canvas_calls():
    found = []
    for path in _sources():
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        for node in ast.walk(ast.parse(text)):
            if not isinstance(node, ast.Call):
                continue
            name = _dotted(node.func)
            if name in ["requests." + verb for verb in VERBS] + ["urllib.request.Request", "urllib.request.urlopen"]:
                segment = ast.get_source_segment(text, node) or ""
                if any(marker in segment for marker in MARKERS):
                    found.append("%s:%d" % (os.path.relpath(path, STACKS).replace(os.sep, "/"), node.lineno))
    return found


def _ceiling():
    with open(RATCHET, encoding="utf-8") as fh:
        return json.load(fh)["max"]


def test_raw_canvas_http_does_not_exceed_ratchet():
    found = raw_canvas_calls()
    assert len(found) <= _ceiling(), (
        "%d raw HTTP calls to the canvas, over the ratchet (%d): use rigcore.canvas.request - %s"
        % (len(found), _ceiling(), ", ".join(found)))


def test_ratchet_equals_the_count_so_it_only_falls():
    found = raw_canvas_calls()
    assert len(found) == _ceiling(), (
        "raw-canvas-http-ratchet.json says %d, the count is %d: lower `max` to the count (it never rises) - %s"
        % (_ceiling(), len(found), ", ".join(found)))
