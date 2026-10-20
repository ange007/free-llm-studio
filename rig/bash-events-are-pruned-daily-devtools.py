#!/usr/bin/env python3
"""The canvas's `bash_events` terminal log is pruned once a day by the hourly `rig-worktree-gc` pass (LXC 109). Idempotent install of that change.

Measured 2026-10-05 on 109: /root/.openhands-canvas/agent-canvas/bash_events held about 1.8 M one-file-per-command JSON files, 1.04 M of them (7.1 GB)
older than five days and never read again; the root disk of 109 was 68% full. `rig-worktree-gc` (which the hourly timer already runs after
`rig-test-env gc`) gains `prune_bash_events` / `bash_events_pass`: once a day, with `--apply`, files older than the registry setting
`canvas.bash_events_keep_days` (default 5; the key is in rigcore.common.settings, read when 109's rigcore carries it, else 5) are deleted, except a
command that names a live room's id and the outputs of that command. A canvas that cannot say which rooms are live means no pruning. No new unit and
no new timer; `--bash-events-only [--apply] [--manifest FILE]` runs just this pass, now.

File, on devtools (run on 109):  /usr/local/bin/rig-worktree-gc

The file is touched only when its live md5 is exactly the 'from' md5 (the live file on 2026-10-05, which is origin/main's at BASE); the 'to' md5
means "already installed"; anything else is drift and NOTHING is written. The patched text must come out with the 'to' md5 (the repo's file) before
it is written. A first backup `.bak-bash-events` is kept beside the file; --rollback restores it. Writes only with --apply.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply]
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import sys

SLUG = "bash-events"
BASE = "660f04e"
# (repo path, live path, md5 'from' = the live file now, md5 'to' = the repo's file after this change, python?)
FILES = [
    ("devtools-stacks/host-scripts/rig-worktree-gc", "/usr/local/bin/rig-worktree-gc",
     "b5956f05303cb1fdad70bb6d576ee868", "31fcf681bd76e3ac04a6c0b61c225d6c", True),
]

STEPS = """
Installed. Now:
  1. rig-worktree-gc --bash-events-only                       (dry run: how many files are older than the age, how many a live room keeps)
  2. rig-worktree-gc --bash-events-only --apply --manifest F  (the one-off clean-up; F gets one '<size> <name>' line per file removed)
  3. the hourly timer's next pass does the rest once a day (stamp /var/lib/rig/bash-events-prune.stamp, 23 h)
  4. canvas.bash_events_keep_days appears in the panel's settings once the rig-core install carries it
     (devtools-stacks/rig-core/install --ref <sha>); until then 109 uses the default, 5 days
Rollback:  python3 this.py --rollback --apply   (restores the backup)
"""

DIFF = r'''diff --git a/devtools-stacks/host-scripts/rig-worktree-gc b/devtools-stacks/host-scripts/rig-worktree-gc
index ae79b4c..626b0de 100644
--- a/devtools-stacks/host-scripts/rig-worktree-gc
+++ b/devtools-stacks/host-scripts/rig-worktree-gc
@@ -51,14 +51,24 @@ For every `.worktrees/<cid>/<project>` directory this finds:
      "one branch per task" - rig-autodispatch, 2026-09-27 - means the branch is the durable record,
      not the worktree).
 
+Besides the trees, an `--apply` pass prunes the canvas's `bash_events` directory once a day
+(`prune_bash_events`): one JSON file per terminal command and per output, 1.04 M files and 7.1 GB by
+2026-10-05, nothing ever read again once the command is old. Files older than the registry setting
+`canvas.bash_events_keep_days` (default 5) go, except those that belong to a live room (a command whose
+file names a live conversation's id, and the outputs of that command). A canvas that cannot be asked
+which rooms are live means no pruning that day.
+
 Default is read-only: every line below says what WOULD happen. Only `--apply` acts. The daily timer
 (`rig-worktree-gc.timer`) always passes `--apply`.
 """
 import argparse
+import datetime
 import json
 import os
+import re
 import subprocess
 import sys
+import time
 import urllib.error
 import urllib.request
 
@@ -93,6 +103,16 @@ EXCLUDE_DIRS = ("node_modules", "vendor")
 # The two integration-worktree families that must never be touched here (module docstring, clause 1).
 MERGE_PREFIXES = ("_merge-", "_cfapply-")
 
+# The canvas's terminal log: <YYYYMMDDHHMMSSffffff>_BashCommand_<id> and
+# <ts>_BashOutput_<command id>_<id>, one small JSON file each, in one flat directory.
+BASH_EVENTS_DIR = os.environ.get("RIG_BASH_EVENTS_DIR", "/root/.openhands-canvas/agent-canvas/bash_events")
+BASH_EVENTS_STAMP = os.environ.get("RIG_BASH_EVENTS_STAMP", "/var/lib/rig/bash-events-prune.stamp")
+BASH_EVENTS_KEEP_DAYS = 5            # the registry default of canvas.bash_events_keep_days
+BASH_EVENTS_EVERY_S = 23 * 3600      # "daily" on an hourly timer: the stamp is a little under a day
+RIGCORE = os.environ.get("RIG_WORKTREE_GC_RIGCORE", "/usr/local/lib/free-llm")
+LIVE_STATES = SKIP_STATES - {"error"}
+_BASH_EVENT_NAME = re.compile(r"^(\d{20})_(BashCommand|BashOutput)_([0-9a-f]{32})")
+
 
 def say(text):
     sys.stdout.write(text + "\n")
@@ -553,12 +573,156 @@ def report(rows, apply_):
     return "\n".join(lines)
 
 
+# ------------------------------------------------------------------------------------------------ bash_events
+
+def bash_events_keep_days():
+    """`canvas.bash_events_keep_days` from the settings registry when this host has it, else the default
+    (5): this script runs on a host whose rigcore may be older than the key."""
+    if os.path.isdir(RIGCORE) and RIGCORE not in sys.path:
+        sys.path.append(RIGCORE)
+    try:
+        from rigcore.common import settings
+        return int(settings.get("canvas.bash_events_keep_days"))
+    except Exception:                                              # noqa: BLE001 - no package or no key yet
+        return BASH_EVENTS_KEEP_DAYS
+
+
+def live_room_ids():
+    """Ids (with dashes) of the conversations that are alive: every one the canvas lists whose status is not
+    finished/error. Raises on any failure - a pass that cannot tell which rooms are live prunes nothing."""
+    ids, page = set(), None
+    while True:
+        url = "%s/api/conversations/search?limit=100%s" % (CANVAS.rstrip("/"), "&page_id=" + page if page else "")
+        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "rig-worktree-gc"}),
+                                    timeout=60) as answer:
+            body = json.loads(answer.read().decode("utf-8"))
+        for item in body.get("items") or []:
+            if (item.get("execution_status") or "") in LIVE_STATES:
+                ids.add(str(item.get("id") or ""))
+        page = body.get("next_page_id")
+        if not page:
+            return {i for i in ids if i}
+
+
+def bash_event_time(name):
+    """Epoch seconds from the leading UTC timestamp of a bash_events file name, or None if it is not one."""
+    found = _BASH_EVENT_NAME.match(name)
+    if not found:
+        return None
+    try:
+        stamp = datetime.datetime.strptime(found.group(1)[:14], "%Y%m%d%H%M%S")
+    except ValueError:
+        return None
+    return stamp.replace(tzinfo=datetime.timezone.utc).timestamp()
+
+
+def prune_bash_events(keep_days, live_ids, apply_, directory=None, now=None, manifest=None):
+    """Delete `bash_events` files older than `keep_days`, keeping what belongs to a live room.
+
+    A room's file is a BashCommand whose text names the room's id (its cwd is the room's worktree) and every
+    BashOutput of that command. A name that is not a bash event is never touched. Returns a dict of counts and
+    bytes; with `apply_` false nothing is deleted. `manifest`, when given, is a text file object that gets one
+    `<size> <name>` line per deleted file."""
+    directory = directory or BASH_EVENTS_DIR
+    now = time.time() if now is None else now
+    cutoff = now - keep_days * 86400
+    old, kept_live = [], set()
+    live_ids = [i for i in live_ids if i]
+    with os.scandir(directory) as entries:
+        for entry in entries:
+            when = bash_event_time(entry.name)
+            if when is None or when >= cutoff or not entry.is_file(follow_symlinks=False):
+                continue
+            old.append(entry.name)
+    if live_ids:
+        for name in old:
+            if "_BashCommand_" not in name:
+                continue
+            try:
+                with open(os.path.join(directory, name), encoding="utf-8", errors="replace") as handle:
+                    text = handle.read()
+            except OSError:
+                continue
+            if any(one in text for one in live_ids):
+                kept_live.add(_BASH_EVENT_NAME.match(name).group(3))
+    result = {"scanned_old": len(old), "kept_live": 0, "removed": 0, "bytes": 0, "failed": 0}
+    for name in old:
+        if _BASH_EVENT_NAME.match(name).group(3) in kept_live:
+            result["kept_live"] += 1
+            continue
+        path = os.path.join(directory, name)
+        try:
+            size = os.lstat(path).st_size
+            if apply_:
+                os.unlink(path)
+        except FileNotFoundError:
+            continue
+        except OSError:
+            result["failed"] += 1
+            continue
+        result["removed"] += 1
+        result["bytes"] += size
+        if manifest is not None:
+            manifest.write("%d %s\n" % (size, name))
+    return result
+
+
+def bash_events_pass(apply_, force=False, manifest=None):
+    """The daily pass: skipped (returns None) when the last one is under a day old, unless `force`. The stamp is
+    written only after an applied pass that deleted without a failure."""
+    if apply_ and not force:
+        try:
+            if time.time() - os.path.getmtime(BASH_EVENTS_STAMP) < BASH_EVENTS_EVERY_S:
+                return None
+        except OSError:
+            pass
+    if not os.path.isdir(BASH_EVENTS_DIR):
+        return None
+    days = bash_events_keep_days()
+    try:
+        live = live_room_ids()
+    except Exception as error:                                     # noqa: BLE001
+        say("[!!] bash_events: the canvas did not say which rooms are live (%s) - nothing pruned" % str(error)[:100])
+        return None
+    result = prune_bash_events(days, live, apply_, manifest=manifest)
+    say("bash_events: older than %d days %d, kept for %d live room(s) %d, %s %d (%.1f MB)%s" % (
+        days, result["scanned_old"], len(live), result["kept_live"], "removed" if apply_ else "would remove",
+        result["removed"], result["bytes"] / 1e6, ", %d FAILED" % result["failed"] if result["failed"] else ""))
+    if apply_ and not result["failed"]:
+        try:
+            os.makedirs(os.path.dirname(BASH_EVENTS_STAMP), exist_ok=True)
+            with open(BASH_EVENTS_STAMP, "w") as handle:
+                handle.write("%d\n" % time.time())
+        except OSError as error:
+            say("[!!] bash_events: could not write %s (%s)" % (BASH_EVENTS_STAMP, error))
+    return result
+
+
 def main(argv=None):
     parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
     parser.add_argument("--apply", action="store_true",
                         help="act on the plan - default is read-only (list what would happen)")
+    parser.add_argument("--bash-events-only", action="store_true",
+                        help="run only the bash_events prune, now, whatever the daily stamp says")
+    parser.add_argument("--manifest", help="with --bash-events-only --apply: write one '<size> <name>' line per file removed")
     args = parser.parse_args(argv)
 
+    if args.bash_events_only:
+        handle = open(args.manifest, "w", encoding="utf-8") if args.manifest and args.apply else None
+        try:
+            outcome = bash_events_pass(args.apply, force=True, manifest=handle)
+        finally:
+            if handle:
+                handle.close()
+        return 0 if outcome is not None else 1
+
+    # First, and whatever happens to the tree sweep below (an unmounted NFS returns early): the
+    # terminal log is on this host's own disk and a full disk takes the canvas down.
+    try:
+        bash_events_pass(args.apply)
+    except Exception as error:                                     # noqa: BLE001 - never stop the tree sweep
+        say("[!!] bash_events: %s" % str(error)[:160])
+
     if not os.path.isdir(WORKTREES_ROOT):
         say("[!!] %s is not mounted here - nothing to scan" % WORKTREES_ROOT)
         return 1
'''


def split_diff(text):
    """{repo path: [hunk, ...]} where a hunk is [(op, line), ...], from a `git diff`."""
    files, hunks, hunk = {}, None, None
    for line in text.strip("\n").split("\n"):
        if line.startswith("diff --git "):
            hunks, hunk = [], None
            files[line.split(" b/", 1)[1].strip()] = hunks
        elif hunks is None:
            continue
        elif line.startswith("@@"):
            hunk = []
            hunks.append(hunk)
        elif hunk is not None and line == "":
            hunk.append((" ", ""))
        elif hunk is not None and line[:1] in (" ", "-", "+"):
            hunk.append((line[0], line[1:]))
    return files


def find(lines, block):
    n = len(block)
    return [i for i in range(len(lines) - n + 1) if lines[i:i + n] == block]


def sides(hunk):
    return [t for op, t in hunk if op in " -"], [t for op, t in hunk if op in " +"]


def patch_text(src, hunks, path):
    """The patched text; exits on a context that is not found exactly once."""
    lines = src.split("\n")
    for hunk in hunks:
        old, new = sides(hunk)
        where = find(lines, old)
        if len(where) != 1:
            sys.exit("%s: a hunk's context was found %d times (the live file is not the one this was written against): %r"
                     % (path, len(where), old[:2]))
        lines[where[0]:where[0] + len(old)] = new
    return "\n".join(lines)


def md5_text(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read(path):
    return io.open(path, encoding="utf-8", newline="").read()


def write(real, text):
    """Write `text` at `real` in one step, after keeping the FIRST backup of what was there."""
    tmp = real + ".tmp-" + SLUG
    io.open(tmp, "w", encoding="utf-8", newline="").write(text)
    backup = real + ".bak-" + SLUG
    if not os.path.exists(backup):
        shutil.copy2(real, backup)
    shutil.copymode(real, tmp)
    os.replace(tmp, real)


def rollback(root, apply):
    for _repo, live, _before, _after, _py in FILES:
        real = root + live
        backup = real + ".bak-" + SLUG
        what = "restore the backup" if os.path.exists(backup) else "no backup: nothing to undo"
        print("%s: %s" % (real, what if apply else "would " + what))
        if apply and os.path.exists(backup):
            shutil.copy2(backup, real)
    if not apply:
        print("\n(nothing was changed: add --apply)")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="undo this install (with --apply)")
    args = ap.parse_args()
    if args.rollback:
        return rollback(args.root, args.apply)
    hunks = split_diff(DIFF)
    plan, drift = [], []
    for repo, live, before, after, is_python in FILES:
        real = args.root + live
        if not os.path.exists(real):
            drift.append("%s does not exist - this is not the host this change was written for" % real)
            continue
        text = read(real)
        have = md5_text(text)
        if have == after:
            print("%s: already installed (md5 %s)" % (real, have))
        elif have != before:
            drift.append("%s: md5 %s is neither the file this was written against (%s) nor the installed file (%s)" % (real, have, before, after))
        else:
            new = patch_text(text, hunks[repo], real)
            if md5_text(new) != after:
                drift.append("%s: the patch gives md5 %s, not the repo's %s" % (real, md5_text(new), after))
            else:
                if is_python:
                    ast.parse(new)
                plan.append((real, new))
                print("%s: md5 %s as expected" % (real, have))
    if drift:
        for line in drift:
            print("DRIFT " + line)
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    if not plan:
        print("already installed: every file has the repo's md5, nothing to do")
        return 0
    for real, new in plan:
        if not args.apply:
            print("%s: would be patched" % real)
        else:
            write(real, new)
            print("%s: patched (first backup %s.bak-%s)" % (real, real, SLUG))
    if args.apply:
        print(STEPS)
    else:
        print("\n(nothing was written: add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
