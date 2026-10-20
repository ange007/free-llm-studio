#!/usr/bin/env python3
"""The sixth caller: `conversation-mcp`, which is a container and so cannot read the host's `.env`.

The three host scripts patched by `.canvasheader.py` read `/opt/stacks/agent-canvas/.env` at call
time. This one runs inside docker with no sight of that file, so the value has to be handed to it the
way every other secret reaches a stack here — through its own `env_file: .env`, which `oh-provision`
step 5b now writes the key into. `CANVAS_SESSION_KEY` is the name the bridge's `.env` already uses for
this on the live host, so it is not a new one.

`requests` is used here rather than `urllib`, and there are four call sites, so the session goes in one
`requests.Session` built once at import instead of four header dictionaries.

    python3 .canvasheader-mcp.py            check the anchors, change nothing
    python3 .canvasheader-mcp.py --apply    write, .bak-canvasheader beside every file changed
"""
import ast
import os
import sys

SLUG = "canvasheader"
ROOT = os.environ.get("RIG_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STACK = os.path.join(ROOT, "devtools-stacks", "conversation-mcp")
APPLY = "--apply" in sys.argv[1:]

SERVER_OLD = '''CANVAS_URL = os.environ.get("CANVAS_BASE_URL", "http://agent-canvas:8000")
TIMEOUT = float(os.environ.get("CANVAS_TIMEOUT", "120"))
'''

SERVER_NEW = '''CANVAS_URL = os.environ.get("CANVAS_BASE_URL", "http://agent-canvas:8000")
TIMEOUT = float(os.environ.get("CANVAS_TIMEOUT", "120"))

# The canvas will not "run wide-open by default": on a host where `LOCAL_BACKEND_API_KEY` is blank it
# mints a session key and answers `401 {"detail":"Unauthorized"}` to every route, and this container
# has no way to read the key file that lands on the host. `oh-provision` step 5b pins the value and
# writes it into this stack's own `.env`, which compose hands over as `CANVAS_SESSION_KEY`.
#
# One session rather than a header argument at each of the four call sites: adding the fifth call is
# how the header gets forgotten.
CANVAS = requests.Session()
if os.environ.get("CANVAS_SESSION_KEY"):
    CANVAS.headers["X-Session-API-Key"] = os.environ["CANVAS_SESSION_KEY"]
'''

COMPOSE_OLD = '''    environment:
    # The agent server is reachable by name only from its own network; the port is bound to localhost on the host.
    - CANVAS_BASE_URL=http://agent-canvas:8000
'''

COMPOSE_NEW = '''    environment:
    # The agent server is reachable by name only from its own network; the port is bound to localhost on the host.
    - CANVAS_BASE_URL=http://agent-canvas:8000
    # Empty is the live rig's answer and means "the canvas enforces nothing", which is what pinning
    # LOCAL_BACKEND_API_KEY produces. It is here so a host that does enforce can fill it in one place.
    - CANVAS_SESSION_KEY=${CANVAS_SESSION_KEY:-}
'''

CALLS = [
    ('        response = requests.get(CANVAS_URL + "/api/conversations/search?limit=20", timeout=15)\n',
     '        response = CANVAS.get(CANVAS_URL + "/api/conversations/search?limit=20", timeout=15)\n'),
    ('        response = requests.post("%s/api/conversations/%s/condense" % (CANVAS_URL, cid), timeout=TIMEOUT)\n',
     '        response = CANVAS.post("%s/api/conversations/%s/condense" % (CANVAS_URL, cid), timeout=TIMEOUT)\n'),
    ('        response = requests.get("%s/api/conversations/search?limit=20" % CANVAS_URL, timeout=15)\n',
     '        response = CANVAS.get("%s/api/conversations/search?limit=20" % CANVAS_URL, timeout=15)\n'),
    # The fourth: `switch_llm`, whose body spans twenty lines. Only the call itself moves.
    ('        response = requests.post(\n            "%s/api/conversations/%s/switch_llm" % (CANVAS_URL, cid),\n',
     '        response = CANVAS.post(\n            "%s/api/conversations/%s/switch_llm" % (CANVAS_URL, cid),\n'),
]

EDITS = [
    (os.path.join(STACK, "server.py"), [(SERVER_OLD, SERVER_NEW)] + CALLS),
    (os.path.join(STACK, "compose.yaml"), [(COMPOSE_OLD, COMPOSE_NEW)]),
]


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
                      % (name, found, old.strip()[:100]))
                rc = 1
                text = None
                break
            line = text[:text.index(old)].count("\n") + 1
            print("  %s: line %d" % (name, line))
            text = text.replace(old, new, 1)
        if text is None or text == before:
            continue
        if path.endswith(".py"):
            try:
                ast.parse(text)
                print("       ast.parse ok")
            except SyntaxError as error:
                print("  [!!] %s: %s" % (name, str(error)[:200]))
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
