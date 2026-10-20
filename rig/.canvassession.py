#!/usr/bin/env python3
"""Give `canvas-agent-profiles` the session key the canvas mints for itself on a fresh host.

Found while proving finding 11 on a clean container, and it is a *second* reason the same tool cannot
run there. The one-line 404 tolerance (patched by `.llmprofiles.py`) is unreachable behind it:

    HTTP 401 {"detail":"Unauthorized"}
    urllib.error.HTTPError: HTTP Error 401: Unauthorized
      File "/usr/local/bin/canvas-agent-profiles", line 76, in main
        settings = (req(BASE + "/settings").get("agent_settings") or {})

Why a fresh host answers 401 when the live rig answers 200: `agent-canvas`'s `entrypoint.sh` refuses to
"run wide-open by default". With `LOCAL_BACKEND_API_KEY` blank — which is every fresh host, because no
installer can carry an `.env` (finding 3) — it mints a key, persists it to
`$STATE_DIR/api-key.txt` and exports it as `OH_SESSION_API_KEYS_0`. On the live rig
`LOCAL_BACKEND_API_KEY` *is* set, so that export never happens and `session_api_keys` stays empty,
which is why every host-side tool has always been able to call the canvas with no credential at all.

This patch fixes the one tool the task named. It does not fix the others, and it should not pretend to:
`review-server`, `room_keys.py`, `canvas-lane-follow`, `canvas-verify`, `canvas-watch` and
`conversation-mcp` all call the canvas unauthenticated too, and the choice between teaching six more
files to read a key file and pinning `LOCAL_BACKEND_API_KEY` once in `oh-provision` is the owner's.

    python3 .canvassession.py            check the anchors, change nothing
    python3 .canvassession.py --apply    write, .bak-canvassession beside the file changed
"""
import ast
import os
import sys

SLUG = "canvassession"
ROOT = os.environ.get("RIG_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(ROOT, "devtools-stacks", "host-scripts", "canvas-agent-profiles")
APPLY = "--apply" in sys.argv[1:]

OLD_IMPORTS = '''import json
import sys
import urllib.error
import urllib.request
'''

NEW_IMPORTS = '''import io
import json
import os
import sys
import urllib.error
import urllib.request
'''

OLD_BASE = '''BASE = "http://localhost:8000/api"
SUFFIX_FILE = "/etc/openhands/system-suffix.md"
'''

NEW_BASE = '''BASE = "http://localhost:8000/api"
SUFFIX_FILE = "/etc/openhands/system-suffix.md"

# The canvas closes itself when the compose file hands it no key: with `LOCAL_BACKEND_API_KEY` blank
# `entrypoint.sh` mints one, persists it here and requires it on every route. A fresh host is exactly
# that case, so without this the tool dies on its first call with `HTTP Error 401: Unauthorized`.
CANVAS_ENV = os.environ.get("CANVAS_ENV_FILE", "/opt/stacks/agent-canvas/.env")
API_KEY_FILE = os.environ.get(
    "CANVAS_API_KEY_FILE", "/root/.openhands-canvas/agent-canvas/api-key.txt")


def _env_value(path, name):
    """One `NAME=value` out of a docker `.env`."""
    try:
        for line in io.open(path, encoding="utf-8", errors="replace"):
            line = line.strip()
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def _session_key():
    """Whichever of the four places holds it here. Sending one the canvas has no use for is harmless:
    with `session_api_keys` empty the check is skipped outright, which is the live rig's case."""
    if os.environ.get("SESSION_API_KEY"):
        return os.environ["SESSION_API_KEY"]
    for value in (_env_value(CANVAS_ENV, "SESSION_API_KEY"),
                  _env_value(CANVAS_ENV, "LOCAL_BACKEND_API_KEY")):
        if value:
            return value
    try:
        with io.open(API_KEY_FILE, encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return ""
'''

OLD_HEADERS = '''    r = urllib.request.Request(url, data=data, method=method,
                               headers={"Content-Type": "application/json"})
'''

NEW_HEADERS = '''    headers = {"Content-Type": "application/json"}
    key = _session_key()
    if key:
        headers["X-Session-API-Key"] = key
    r = urllib.request.Request(url, data=data, method=method, headers=headers)
'''

EDITS = [(OLD_IMPORTS, NEW_IMPORTS), (OLD_BASE, NEW_BASE), (OLD_HEADERS, NEW_HEADERS)]


def write(path, text):
    tmp = path + ".tmp-" + SLUG
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def main():
    with open(TARGET, encoding="utf-8", newline="") as fh:
        before = fh.read()
    text = before
    for old, new in EDITS:
        found = text.count(old)
        if found != 1:
            print("  [!!] anchor appears %d times, expected 1:\n        %s"
                  % (found, old.splitlines()[0][:100]))
            return 1
        line = text[:text.index(old)].count("\n") + 1
        print("  canvas-agent-profiles: line %d, %d -> %d lines"
              % (line, old.count("\n"), new.count("\n")))
        text = text.replace(old, new, 1)
    ast.parse(text)
    print("       ast.parse ok")
    if not APPLY:
        print("       [ ? ] would write (%d -> %d bytes)" % (len(before), len(text)))
        return 0
    bak = TARGET + ".bak-" + SLUG
    if not os.path.exists(bak):
        write(bak, before)
    write(TARGET, text)
    print("       [ -> ] written, %s kept" % os.path.basename(bak))
    return 0


if __name__ == "__main__":
    sys.exit(main())
