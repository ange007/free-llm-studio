#!/usr/bin/env python3
"""fetch_events filters by kind itself, for one kind as well as several.

Measured 2026-09-27 on live room c40bb95f: fetch_events(kinds=["MessageEvent"]) sent only the server-side
`kind__eq`, which the canvas events-search ignores - it returned ActionEvent 43, HookExecutionEvent 41,
ObservationEvent 40 ... and MessageEvent 10+9+1. The client-side filter ran only for len(kinds) != 1. With
92ffa70's refusal_streak() on top, 53 of 54 "agent answers" read as degenerate (a tool call has no text), so
every running room would have tripped a refusal streak and been re-laned. Filter always.

Run on devtools as root: python3 this.py [/opt/stacks/oh-telegram/bridge.py]  (bind mount: written in place)
"""
import ast, hashlib, os, sys
PATH = sys.argv[1] if len(sys.argv) > 1 else "/opt/stacks/oh-telegram/bridge.py"
BAK = PATH + ".bak-fetch-events-filters-kinds-itself"
MARK = "fetch-events-filters-kinds-itself"
OLD = """    out.sort(key=lambda e: e.get("timestamp") or "")
    if kinds and len(kinds) != 1:
        out = [e for e in out if e.get("kind") in kinds]
"""
NEW = """    out.sort(key=lambda e: e.get("timestamp") or "")
    # fetch-events-filters-kinds-itself: the canvas ignores `kind__eq` (2026-09-27, room c40bb95f: asked for
    # MessageEvent, got every kind), so the filter is ours for one kind too - not only for several.
    if kinds:
        out = [e for e in out if e.get("kind") in kinds]
"""
t = open(PATH, encoding="utf-8").read()
if MARK in t:
    print("already installed (md5 %s)" % hashlib.md5(t.encode()).hexdigest()[:8]); sys.exit(0)
if t.count(OLD) != 1:
    sys.exit("anchor miss (%d)" % t.count(OLD))
t = t.replace(OLD, NEW, 1); ast.parse(t)
if not os.path.exists(BAK) and PATH.startswith("/opt/"):
    open(BAK, "w", encoding="utf-8").write(open(PATH, encoding="utf-8").read())
with open(PATH, "r+", encoding="utf-8") as f:
    f.seek(0); f.write(t); f.truncate()
c = open(PATH, encoding="utf-8").read()
if c.count(MARK) != 1 or "if kinds and len(kinds) != 1:" in c:
    sys.exit("post-install assertion failed")
print("installed, md5 %s" % hashlib.md5(c.encode()).hexdigest()[:8])
