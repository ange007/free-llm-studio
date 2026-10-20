# -*- coding: utf-8 -*-
"""Refuse to resume a room while the gateway has nothing that answers, and say so on the page.

`model-guard` writes `paused_until` when every agent lane is spent; `canvas-lane-follow` drops that into
`lane-pause.json`. Resuming a room in that state spends its iteration budget on 429s and gets it marked
stuck again - so the button says no, with the time the allowance comes back, and the dashboard carries the
same line at the top so nobody has to guess why.
"""
import io
import re

SERVER = "/usr/local/bin/review-server"
text = io.open(SERVER, encoding="utf-8").read()

# ---- 1. a helper next to the other small readers
HELPER = '''
def lane_pause():
    """{"until": epoch, "reason": str} while the gateway has no lane that answers, else {}."""
    try:
        data = json.load(io.open("/var/lib/review-server/lane-pause.json", encoding="utf-8"))
    except Exception:                                              # noqa: BLE001 - no file means no pause
        return {}
    return data if int(data.get("until") or 0) > time.time() else {}

'''
ANCHOR = "\ndef note_action("
if "def lane_pause(" not in text:
    if ANCHOR not in text:
        raise SystemExit("  [!!] the anchor for the helper moved - check by hand")
    text = text.replace(ANCHOR, HELPER + ANCHOR, 1)
    print("  lane_pause() added")

# ---- 2. the run button honours it
OLD = ('            if action == "run" and status not in ("error", "stuck", "idle", "paused", ""):')
NEW = ('            held = lane_pause() if action == "run" else {}\n'
       '            if held:\n'
       '                left = int((int(held["until"]) - time.time()) // 60)\n'
       '                return self._json({"ok": False, "error":\n'
       '                                   "the gateway has no lane that answers - the allowance resets in "\n'
       '                                   "%d min, and it resumes by itself then" % left}, 409)\n'
       '            if action == "run" and status not in ("error", "stuck", "idle", "paused", ""):')
if "held = lane_pause()" not in text:
    if OLD not in text:
        raise SystemExit("  [!!] the run guard is not where this patch expects it")
    text = text.replace(OLD, NEW, 1)
    print("  the run action now refuses while the lanes are spent")

# ---- 3. the health endpoint carries it, so the page can show one line instead of a mystery
if '"lane_pause"' not in text:
    match = re.search(r"\n(\s+)def dash_health\(", text)
    if not match:
        raise SystemExit("  [!!] dash_health not found")
    body_start = text.index("\n", match.end())
    # the endpoint builds a dict and returns it; add the key to whatever it returns
    ret = text.index("return ", body_start)
    end = text.index("\n", ret)
    line = text[ret:end]
    if line.startswith("return {"):
        text = text[:ret] + line.replace("return {", "return {\"lane_pause\": lane_pause(), ", 1) + text[end:]
        print("  /api/dash/health carries lane_pause")
    else:
        print("  [..] dash_health returns %r - add the key by hand" % line[:40])

io.open(SERVER + ".bak-lanepause", "w", encoding="utf-8").write(
    io.open(SERVER, encoding="utf-8").read())
io.open(SERVER, "w", encoding="utf-8", newline="\n").write(text)

import ast                                                          # noqa: E402 - after the edit on purpose
ast.parse(text)
print("  review-server parses")
