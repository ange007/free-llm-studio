#!/usr/bin/env python3
"""rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round, Phase 4 canary.

The observation-trim + read-cache pilot (`obs-cap-guard.py` / `dedupe-reads.py`) is opt-in per
conversation, read fresh off `hooks-state/pilot-<cid>.json`, toggled today only by an operator running
`pilot-room-flag <cid> on --trim --cache` by hand. `docs/research/2026-09-29-room-context-budget.md`
Phase 4 named the least invasive automatic attach point: `rig-autodispatch` already learns a fresh
room's cid the moment its own `dispatch()` call succeeds, on the same host `pilot-room-flag` is
installed on - no `bridge.py`/`review-server` change (both owned by another agent), no new watcher
process, no ssh hop.

This patches `/usr/local/bin/rig-autodispatch` in three anchored hunks:
  1. two new constants (`PILOT_CANARY_PROJECTS`, env-overridable, default `components/pie-js`;
     `PILOT_ROOM_FLAG_BIN`) next to the file's other env-configurable constants;
  2. `maybe_enable_pilot_canary(project, cid)` - best-effort, never raises, right beside `dispatch()`;
  3. the two-line call site right after `cid` is known, in `run()`.

Idempotent: a second run finds `maybe_enable_pilot_canary` already present and exits 0 having changed
nothing. Rollback, one command, no redeploy: `mv /usr/local/bin/rig-autodispatch.bak-pie-js-pilot-canary
/usr/local/bin/rig-autodispatch` (this script's own backup name). A lighter-weight rollback that needs
no file restore at all: set `PILOT_CANARY_PROJECTS=` (empty) in this service's environment - the canary
then flags no project, next tick, and the file stays as installed.

    python3 .pie-js-rooms-get-the-trim-cache-pilot-automatically.py /usr/local/bin/rig-autodispatch
"""
import ast
import os
import shutil
import subprocess
import sys
import tempfile

SLUG = "pie-js-pilot-canary"
MARKER = "def maybe_enable_pilot_canary(project, cid):"

HUNK1_OLD = 'NOTIFY = os.environ.get("RIG_NOTIFY", "/usr/local/bin/rig-notify")\n'
HUNK1_NEW = '''NOTIFY = os.environ.get("RIG_NOTIFY", "/usr/local/bin/rig-notify")
# rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round, Phase 4: the observation-
# trim + read-cache pilot (obs-cap-guard.py / dedupe-reads.py) is opt-in per conversation, read fresh off
# hooks-state/pilot-<cid>.json - nothing else needs to change for a room to get it. This is the
# automatic attach point the research doc named: this scheduler already learns a fresh room's cid the
# moment `dispatch()` succeeds (see `cid = str(answer.get("cid") or "")` below), on the same host
# `pilot-room-flag` is installed on - no bridge.py/review-server change, no new watcher process, no
# ssh. Empty string disables the canary outright without touching this file (see
# `maybe_enable_pilot_canary()`'s own docstring for the one-command rollback).
PILOT_CANARY_PROJECTS = {p.strip() for p in
                         os.environ.get("PILOT_CANARY_PROJECTS", "components/pie-js").split(",")
                         if p.strip()}
PILOT_ROOM_FLAG_BIN = os.environ.get("PILOT_ROOM_FLAG_BIN", "/usr/local/bin/pilot-room-flag")
'''

HUNK2_OLD = 'def classify_dispatch_failure(http_status, reason):\n'
HUNK2_NEW = '''def maybe_enable_pilot_canary(project, cid):
    """Best-effort `pilot-room-flag <cid> on --trim --cache` for a freshly dispatched canary room.

    Returns a one-line status string to `say()`, or "" when `project` is not in
    `PILOT_CANARY_PROJECTS` (the ordinary case for every project but the canary). Never raises: a
    missing or broken flag binary must not turn an already-successful dispatch into a failed run - the
    room still opens either way, just without the pilot flag, and the next tick tries the next room.

    Rollback, one command, no redeploy: `mv /usr/local/bin/rig-autodispatch.bak-pie-js-pilot-canary
    /usr/local/bin/rig-autodispatch` restores the file this function was added to. A lighter-weight
    toggle that needs no file restore at all: set `PILOT_CANARY_PROJECTS=` (empty) in this service's
    environment and it stops flagging any project, next tick - the flag it already wrote on earlier
    rooms is untouched either way, since `pilot-room-flag <cid> off` is what undoes one room, not this.
    """
    if not cid or project not in PILOT_CANARY_PROJECTS:
        return ""
    try:
        result = subprocess.run([PILOT_ROOM_FLAG_BIN, cid, "on", "--trim", "--cache"],
                                capture_output=True, text=True, timeout=15)
    except Exception as error:                                         # noqa: BLE001
        return "pilot canary: could not run %s: %s" % (PILOT_ROOM_FLAG_BIN, str(error)[:200])
    if result.returncode != 0:
        return "pilot canary: %s exited %d: %s" % (
            PILOT_ROOM_FLAG_BIN, result.returncode, (result.stderr or result.stdout or "").strip()[:200])
    return "pilot canary: trim+cache on for room %s (%s)" % (cid[:8], project)


def classify_dispatch_failure(http_status, reason):
'''

HUNK3_OLD = ('    cid = str(answer.get("cid") or "")\n'
            '    say("dispatched: room %s on %s/%s" % (cid[:8], project, task))\n'
            '    # A success needs no failure cool-off (item 2): only a refusal or an exception leaves last_attempt\n')
HUNK3_NEW = ('    cid = str(answer.get("cid") or "")\n'
            '    say("dispatched: room %s on %s/%s" % (cid[:8], project, task))\n'
            '    pilot_note = maybe_enable_pilot_canary(project, cid)\n'
            '    if pilot_note:\n'
            '        say("  %s" % pilot_note)\n'
            '    # A success needs no failure cool-off (item 2): only a refusal or an exception leaves last_attempt\n')

HUNKS = ((HUNK1_OLD, HUNK1_NEW), (HUNK2_OLD, HUNK2_NEW), (HUNK3_OLD, HUNK3_NEW))


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: %s <path to rig-autodispatch>" % sys.argv[0])
    path = sys.argv[1]
    with open(path, encoding="utf-8", newline="") as fh:
        text = fh.read()

    if MARKER in text:
        print("already applied: %s" % path)
        return 0

    new = text
    for old, replacement in HUNKS:
        n = new.count(old)
        if n != 1:
            sys.exit("FAIL: anchor found %d times (want 1) in %s:\n%s" % (n, path, old[:80]))
        new = new.replace(old, replacement, 1)

    ast.parse(new)

    mode = os.stat(path).st_mode & 0o7777
    fd, tmp = tempfile.mkstemp(prefix=".%s." % SLUG, dir=os.path.dirname(os.path.abspath(path)))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(new)
        check = subprocess.run([sys.executable, "-c", "import ast, sys; ast.parse(open(sys.argv[1], encoding='utf-8').read())", tmp],
                               capture_output=True, text=True, check=False)
        if check.returncode != 0:
            sys.exit("FAIL: post-write ast.parse: %s" % check.stderr.strip())
        os.chmod(tmp, mode)
        shutil.copy2(path, path + ".bak-" + SLUG)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

    with open(path, encoding="utf-8", newline="") as fh:
        after = fh.read()
    if MARKER not in after:
        sys.exit("FAIL: post-install assertion missing (%s)" % MARKER)
    if (os.stat(path).st_mode & 0o7777) != mode:
        sys.exit("FAIL: mode changed on %s" % path)
    print("patched %s, backup %s.bak-%s" % (path, path, SLUG))
    return 0


if __name__ == "__main__":
    sys.exit(main())
