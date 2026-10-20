#!/usr/bin/env python3
"""Send `X-Session-API-Key` on every call to the canvas, from the callers that never did.

The decision this implements: `LOCAL_BACKEND_API_KEY` is pinned at provision time (oh-provision step
5b) rather than six callers learning to fetch a rotating key.

One thing to be exact about, because it changes what this patch is worth. Pinning that variable does
not make the canvas *demand* a header — it makes it stop demanding one. `entrypoint.sh:198` only mints
a session key and exports `OH_SESSION_API_KEYS_0` when `LOCAL_BACKEND_API_KEY` is **blank**; setting it
skips that block, `config.session_api_keys` stays empty, and `sockets.py:152` waves everything through.
That is exactly why the live rig has always answered unauthenticated. So step 5b is what closes the
401, and these headers are not the fix.

What they are is insurance with no cost. A header the canvas has no use for is ignored outright, and a
host whose operator *does* set `SESSION_API_KEY` deliberately — or a future image that stops honouring
the `LOCAL_BACKEND_API_KEY` shortcut — keeps working instead of failing at the first call. Every caller
becomes correct under either posture.

The reader is inlined in each file rather than shared through a module, deliberately. A shared
`.py` would have to be imported from `/usr/local/lib`, and finding 12 of this task is that the
placement of `.py` files is exactly what is broken and unresolved: `bootstrap.sh` copies them to
`/usr/local/bin`, `oh-provision` to `/usr/local/lib`, and `review-server` only looks in the latter.
Twelve lines repeated three times is the cheaper mistake until that is settled.

Two of the six named callers are not here, and neither can be:

  room_keys.py   the file that calls `/api/profiles` is the 477-line one on 109. The repository and the
                 mirror both carry a 363-line version with no canvas caller in it at all — finding 12's
                 "three placements, one importer", still true. Patching the repository's copy would
                 patch a file that never makes the call.
  canvas-watch   112 lines on 109's disk, in no repository and no mirror. The same class of thing the
                 LLM profiles were until tonight.

    python3 .canvasheader.py            check the anchors, change nothing
    python3 .canvasheader.py --apply    write, .bak-canvasheader beside every file changed
"""
import ast
import os
import subprocess
import sys

SLUG = "canvasheader"
ROOT = os.environ.get("RIG_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HS = os.path.join(ROOT, "devtools-stacks", "host-scripts")
APPLY = "--apply" in sys.argv[1:]

# The helper, once, with the file-local name each script wants. `LOCAL_BACKEND_API_KEY` is looked at
# before the state file because it is the value an operator set on purpose; the state file is the key
# the image minted for itself when nobody did.
HELPER = '''

# The canvas refuses to "run wide-open by default": with `LOCAL_BACKEND_API_KEY` blank it mints a
# session key, persists it to $STATE_DIR/api-key.txt and requires it on every route, which is a fresh
# host and answers `401 {"detail":"Unauthorized"}` to everything here. `oh-provision` step 5b pins the
# variable so that never happens, and this is sent anyway: it costs one header, and it keeps this tool
# working on a host that does enforce.
CANVAS_ENV_FILE = os.environ.get("CANVAS_ENV_FILE", "/opt/stacks/agent-canvas/.env")
CANVAS_API_KEY_FILE = os.environ.get(
    "CANVAS_API_KEY_FILE", "/root/.openhands-canvas/agent-canvas/api-key.txt")


def canvas_session_key():
    """The canvas's session key, from whichever place holds it here. Never stored, never printed."""
    if os.environ.get("SESSION_API_KEY"):
        return os.environ["SESSION_API_KEY"]
    try:
        for line in io.open(CANVAS_ENV_FILE, encoding="utf-8", errors="replace"):
            line = line.strip()
            for name in ("SESSION_API_KEY=", "LOCAL_BACKEND_API_KEY="):
                if line.startswith(name) and line.split("=", 1)[1].strip().strip('"'):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    try:
        return io.open(CANVAS_API_KEY_FILE, encoding="utf-8", errors="replace").read().strip()
    except OSError:
        return ""
'''


# ---------------------------------------------------------------- review-server

RS_HELPER_OLD = '''def litellm_key():
    for line in io.open(KEY_FILE, encoding="utf-8", errors="replace"):
        if line.startswith("LITELLM_KEY="):
            return line.split("=", 1)[1].strip().strip('"')
    return ""
'''

RS_HELPER_NEW = RS_HELPER_OLD + HELPER

# `fetch` already carries a URL-prefix-conditional header block for the gateway; the canvas gets the
# symmetric one, in the same shape, rather than a second mechanism.
RS_FETCH_OLD = '''    if room_keys is not None and url.startswith(LITELLM):
        for name, value in room_keys.caller_header("panel").items():
            request.add_header(name, value)
'''

RS_FETCH_NEW = '''    if room_keys is not None and url.startswith(LITELLM):
        for name, value in room_keys.caller_header("panel").items():
            request.add_header(name, value)
    if url.startswith(CANVAS):
        session = canvas_session_key()
        if session:
            request.add_header("X-Session-API-Key", session)
'''

RS_POST_OLD = '''    request = urllib.request.Request(url, data=json.dumps(body).encode(), method=method,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
        return json.loads(raw) if raw.strip() else {}
'''

RS_POST_NEW = '''    headers = {"Content-Type": "application/json"}
    if url.startswith(CANVAS):
        session = canvas_session_key()
        if session:
            headers["X-Session-API-Key"] = session
    request = urllib.request.Request(url, data=json.dumps(body).encode(), method=method,
                                     headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
        return json.loads(raw) if raw.strip() else {}
'''


# ---------------------------------------------------------------- canvas-lane-follow

CLF_HELPER_OLD = '''PANEL_TOKEN_FILE = "/var/lib/review-server/panel-token"
'''

CLF_HELPER_NEW = '''PANEL_TOKEN_FILE = "/var/lib/review-server/panel-token"
''' + HELPER

CLF_REQ_OLD = '''def req(path, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
'''

CLF_REQ_NEW = '''def req(path, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    session = canvas_session_key()
    if session:
        headers["X-Session-API-Key"] = session
    request = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
'''


# ---------------------------------------------------------------- canvas-verify

CV_IMPORTS_OLD = '''import json
import subprocess
import urllib.request
'''

CV_IMPORTS_NEW = '''import io
import json
import os
import subprocess
import urllib.request
'''

CV_HELPER_OLD = '''LEGACY = "http://localhost:3000/api/v1/settings"
CANVAS = "http://localhost:8000/api/settings"


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=40) as r:
            return json.loads(r.read().decode() or "{}")
    except Exception as e:
        return {"__error": str(e)[:80]}
'''

CV_HELPER_NEW = '''LEGACY = "http://localhost:3000/api/v1/settings"
CANVAS = "http://localhost:8000/api/settings"
''' + HELPER + '''

def get(url):
    try:
        request = urllib.request.Request(url)
        session = canvas_session_key()
        if session:
            request.add_header("X-Session-API-Key", session)
        with urllib.request.urlopen(request, timeout=40) as r:
            return json.loads(r.read().decode() or "{}")
    except Exception as e:
        return {"__error": str(e)[:80]}
'''


EDITS = [
    (os.path.join(HS, "review-server"), [(RS_HELPER_OLD, RS_HELPER_NEW),
                                         (RS_FETCH_OLD, RS_FETCH_NEW),
                                         (RS_POST_OLD, RS_POST_NEW)]),
    (os.path.join(HS, "canvas-lane-follow"), [(CLF_HELPER_OLD, CLF_HELPER_NEW),
                                              (CLF_REQ_OLD, CLF_REQ_NEW)]),
    (os.path.join(HS, "canvas-verify"), [(CV_IMPORTS_OLD, CV_IMPORTS_NEW),
                                         (CV_HELPER_OLD, CV_HELPER_NEW)]),
]


def check_syntax(path, text):
    if path.endswith(".py") or (text.startswith("#!") and "python" in text.splitlines()[0]):
        ast.parse(text)
        return "ast.parse ok"
    proc = subprocess.run(["bash", "-n", "-"], input=text.encode(),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    if proc.returncode:
        raise SyntaxError("bash -n: " + proc.stdout.decode()[:400])
    return "bash -n ok"


def write(path, text):
    tmp = path + ".tmp-" + SLUG
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def main():
    rc = 0
    for path, pairs in EDITS:
        name = os.path.relpath(path, ROOT)
        with open(path, encoding="utf-8", newline="") as fh:
            before = fh.read()
        text = before
        for old, new in pairs:
            found = text.count(old)
            if found != 1:
                print("  [!!] %s: anchor appears %d times, expected 1:\n        %s"
                      % (name, found, old.splitlines()[0][:100]))
                rc = 1
                text = None
                break
            line = text[:text.index(old)].count("\n") + 1
            print("  %s: line %d, %d -> %d lines" % (name, line, old.count("\n"), new.count("\n")))
            text = text.replace(old, new, 1)
        if text is None or text == before:
            continue
        try:
            print("       %s" % check_syntax(path, text))
        except (SyntaxError, OSError) as error:
            print("  [!!] %s: %s" % (name, str(error)[:300]))
            rc = 1
            continue
        if not APPLY:
            print("       [ ? ] would write (%d -> %d bytes)" % (len(before), len(text)))
            continue
        bak = path + ".bak-" + SLUG
        if not os.path.exists(bak):
            write(bak, before)
        write(path, text)
        print("       [ -> ] written, %s kept" % os.path.basename(bak))
    return rc


if __name__ == "__main__":
    sys.exit(main())
