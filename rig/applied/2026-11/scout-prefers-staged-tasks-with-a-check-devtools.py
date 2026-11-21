#!/usr/bin/env python3
"""rig-autodispatch prefers staged tasks with a `check:`; the rest are scouted first (LXC 109). Task
rig-bridge-2026-10-04-a-scout-plans-the-task-before-anyone-writes-code + the owner rule of 2026-10-06: a task of at most 3 files WITH a
measurable check, or a stage file with one, goes to a room as it is (no scout call) and is dispatched BEFORE tasks that still need the scout; a
task without a check, with more files, a size marker, a long acceptance or a bad earlier room is scouted first (the scout splits it into stages
with a check each) and only its stages get rooms. The best-ranked task still needing a plan is scouted first in a live tick, so a full queue of
direct tasks never starves it. `scout: skip` in a task file dispatches it as written. The scout's gateway lane is configurable:
AUTODISPATCH_SCOUT_LANE, or `lane` in the `scout` object of scout-policy.json (default: the splitter's own lane); a lane the gateway does not
know (400/403/404) falls back to the default. AUTODISPATCH_PREFER_DIRECT=off or `prefer_direct: false` restores the old order.

The rigcore half (rigcore/scout.py: triage, is_bypass, scout_lane, policy keys) goes through `devtools-stacks/rig-core/install --ref <sha>`;
this script patches only rig-autodispatch and works with the old rigcore too (`triage_ready()`), so the order of the two does not matter.

Patches only the files listed in FILES, each as a unified diff against origin/main at BASE applied by exact context. A file is touched only when
its live md5 is exactly the 'from' md5 (measured on LXC 109 on 2026-10-06 = origin/main at BASE); the 'to' md5 means "already installed";
anything else is drift and NOTHING is written. The patched text must come out with the 'to' md5 (the repo's file) before it is written. A first
backup `.bak-scout-prefers-staged-devtools` is kept beside the file; --rollback restores it. Writes only with --apply. No restart: the timer
picks it up on the next tick.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply]
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import sys
import time

SLUG = "scout-prefers-staged-devtools"
BASE = "1041893"
# repo path -> (live path, md5 'from' = the live file now, None for a NEW file, md5 'to' = the repo's file after this change, python?)
FILES = {
    'devtools-stacks/host-scripts/rig-autodispatch': ('/usr/local/bin/rig-autodispatch', '4015d57ee7ed6c5bffb92698bff2b1fc', '6d805b79bf264539fd5516b2fa26daf5', True),
}
PREREQ = {}
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = 1700
USE_LOCK = False

STEPS = """
Installed. Nothing to restart. Check on the next tick (3 min):
  1. journalctl -u rig-autodispatch --since "-4min" --no-pager | grep -E "triage:|scout|needs the scout"
       want: `triage: N direct, M scout, K staged` and one line per eligible task with its class and reason. With the old rigcore half
       there is no such line (triage_ready() is false) and the order is the old one.
  2. install the rigcore half: devtools-stacks/rig-core/install --ref <the commit of this change>
  3. optional: {"scout": {"lane": "<short-prompt lane>"}} in $PANEL_STATE/scout-policy.json, or AUTODISPATCH_SCOUT_LANE in the unit.
Rollback:  python3 this.py --rollback --apply   (no restart needed).
"""
ROLLBACK_STEPS = """
Rolled back. The next tick runs the old rig-autodispatch (the new rigcore.scout is harmless to it).
"""

DIFF = r'''diff --git a/devtools-stacks/host-scripts/rig-autodispatch b/devtools-stacks/host-scripts/rig-autodispatch
index 8e37372..b53b58d 100644
--- a/devtools-stacks/host-scripts/rig-autodispatch
+++ b/devtools-stacks/host-scripts/rig-autodispatch
@@ -167,6 +167,8 @@ PLAN_DIR = os.environ.get("AUTODISPATCH_PLAN_DIR", os.path.join(PANEL_STATE, "pl
 # this policy file; absent, rigcore.scout.DEFAULT_POLICY stands.
 SCOUT_MODE = os.environ.get("AUTODISPATCH_SCOUT", "on").strip().lower()
 SCOUT_POLICY_FILE = os.environ.get("AUTODISPATCH_SCOUT_POLICY", os.path.join(PANEL_STATE, "scout-policy.json"))
+# `off` keeps the pool's own order instead of putting staged / checked tasks before those that still need the scout.
+PREFER_DIRECT = os.environ.get("AUTODISPATCH_PREFER_DIRECT", "on").strip().lower()
 PROJECTS_ROOT = os.environ.get("PROJECTS_ROOT", "/mnt/mega")
 USAGE_MIRROR = os.environ.get("LITELLM_USAGE_MIRROR",
                               "/mnt/mega/free-llm-studio/devtools-stacks/litellm/usage.json")
@@ -1759,11 +1761,30 @@ def split_complete_for(task):
     return complete
 
 
+def triage_ready():
+    """Whether the installed rigcore.scout knows the triage rules (the rigcore half may be installed after this file)."""
+    return rig_scout is not None and hasattr(rig_scout, "triage")
+
+
 def scout_complete_for(task):
-    """The `complete(system, user)` the scout is given: one completion on the `lead` lane, caller `lead-scout`."""
+    """The `complete(system, user)` the scout is given: one completion on the `lead` lane, caller `lead-scout`. A lane
+    set for the scout (`AUTODISPATCH_SCOUT_LANE`, or `lane` in the scout policy: a short-prompt fast lane once the
+    gateway has one) is asked first; a gateway that does not know it (400/403/404) is asked again on the default."""
     def complete(system, user):
-        return rig_split.gateway_complete(_rig_conf("LITELLM_URL"), rig_split.read_key(SPLIT_KEY_FILE),
-                                          system, user, task=task, caller=rig_scout.SCOUT_CALLER, max_tokens=4000)
+        url, key = _rig_conf("LITELLM_URL"), rig_split.read_key(SPLIT_KEY_FILE)
+        extra = {}
+        lane = rig_scout.scout_lane(rig_scout.load_policy(SCOUT_POLICY_FILE)) if triage_ready() else ""
+        if lane and lane != rig_split.LANE:
+            extra["lane"] = lane
+        try:
+            return rig_split.gateway_complete(url, key, system, user, task=task, caller=rig_scout.SCOUT_CALLER,
+                                              max_tokens=4000, **extra)
+        except urllib.error.HTTPError as exc:
+            if not extra or exc.code not in (400, 403, 404):
+                raise
+            say("  scout lane %s is not available (%s) - asking %s" % (extra["lane"], exc.code, rig_split.LANE))
+            return rig_split.gateway_complete(url, key, system, user, task=task, caller=rig_scout.SCOUT_CALLER,
+                                              max_tokens=4000)
     return complete
 
 
@@ -1857,6 +1878,72 @@ def scout_step(project, task, text, root, state, live, called):
     return "dispatch", "", True
 
 
+_PROMOTED = [None]          # the entry triage_order() moved to the front to be scouted this tick, or None
+_KIND = {}                  # (project, task) -> the class triage_order() gave it this tick
+
+
+def triage_order(candidates, state, live):
+    """`candidates` (best first) reordered so that tasks a room can start on as they are come before tasks that still
+    need the scout (rig-bridge-2026-10-06-the-dispatcher-prefers-staged-tasks-with-a-check). `rigcore.scout.triage`
+    classes each one by rules, no model: `bypass`/`staged` (a stage with a measurable check, or the owner's
+    `scout: skip`), `direct` (a measurable check, at most 3 files, a short acceptance - or already planned by the
+    scout), `scout` (anything else). The order inside a class is the pool's own rank. So that a task that needs the
+    scout is never starved by a full queue of direct ones, the best-ranked one that still has no plan is scouted first
+    in a live tick (its call is the tick's one planning call; a small result is dispatched at once, a large one is
+    split and its stage 1 is the next tick's staged candidate). `AUTODISPATCH_PREFER_DIRECT=off`, or `prefer_direct:
+    false` in the scout policy, keeps the pool's order."""
+    if not triage_ready() or PREFER_DIRECT == "off":
+        return candidates
+    policy = rig_scout.load_policy(SCOUT_POLICY_FILE)
+    if not policy["prefer_direct"]:
+        return candidates
+    records = read_room_failures()
+    scouting = scout_on()
+    tagged, counts, pending = [], {}, None
+    for index, entry in enumerate(candidates):
+        _key, project, row = entry
+        task = row["id"]
+        root = os.path.join(PROJECTS_ROOT, project)
+        tasks_dir = os.path.join(root, "docs", "TASKS")
+        kind, why, planned, cached = rig_scout.TRIAGE_DIRECT, "unchanged: the task file cannot be read", False, None
+        try:
+            with io.open(os.path.join(tasks_dir, task + ".md"), encoding="utf-8", errors="replace") as fh:
+                text = fh.read(200000)
+            cached = (state.get("scout") or {}).get(task)
+            valid = rig_scout.still_valid(cached, root, text)
+            if rig_split is not None and rig_split.has_stages(tasks_dir, task):
+                kind, why = rig_scout.TRIAGE_DIRECT, "its stages exist"
+            elif valid and cached.get("route") in ("small", "medium"):
+                kind, why = rig_scout.TRIAGE_DIRECT, "the scout planned it (%s)" % cached["route"]
+            elif isinstance(cached, dict) and cached.get("status") == "scouted" and not valid:
+                kind, why = rig_scout.TRIAGE_SCOUT, "its scout plan is stale (the task or a planned file changed)"
+            else:
+                got = rig_scout.triage(project, root, task, text, records, policy)
+                kind, why = got["kind"], got["why"]
+                planned = valid
+        except Exception as error:                                       # noqa: BLE001 - a rule that cannot read keeps the order
+            why = "triage not judged (%s)" % str(error)[:80]
+        counts[kind] = counts.get(kind, 0) + 1
+        _KIND[(project, task)] = kind
+        tagged.append((rig_scout.TRIAGE_ORDER[kind], index, entry, kind, why))
+        failed = isinstance(cached, dict) and cached.get("status") in ("unavailable", "invalid") \
+            and time.time() - float(cached.get("at") or 0) < SPLIT_RETRY_H * 3600      # its scout is retried later
+        if kind == rig_scout.TRIAGE_SCOUT and not planned and not failed and pending is None:
+            pending = entry
+    tagged.sort(key=lambda item: (item[0], item[1]))
+    ordered = [item[2] for item in tagged]
+    say("triage: %s" % ", ".join("%d %s" % (counts[k], k) for k in sorted(counts)))
+    for _o, _i, entry, kind, why in tagged[:8]:
+        say("  %-6s %-28s %-62s %s" % (kind, entry[1], entry[2]["id"][:62], why[:120]))
+    if live and scouting and pending is not None and ordered and ordered[0] is not pending:
+        ordered.remove(pending)
+        ordered.insert(0, pending)
+        _PROMOTED[0] = pending
+        say("  %s/%s needs the scout and is asked first, so a full queue of direct tasks never starves it"
+            % (pending[1], pending[2]["id"]))
+    return ordered
+
+
 def pick_after_split(candidates, state, live):
     """The one call site of the scout and the splitter. Walks `candidates` best-first and returns the first
     `(key, project, row)` that may be dispatched as it is.
@@ -1884,6 +1971,10 @@ def pick_after_split(candidates, state, live):
         scout_reminders(state, rig_scout.load_policy(SCOUT_POLICY_FILE))
     called = False
     records = None
+    _PROMOTED[0] = None
+    _KIND.clear()
+    candidates = triage_order(candidates, state, live)
+    promoted = _PROMOTED[0]
     for entry in candidates:
         _key, project, row = entry
         task = row["id"]
@@ -1901,6 +1992,19 @@ def pick_after_split(candidates, state, live):
                 return entry
             continue
         forced, extra, used = False, "", False
+        asked = _KIND.get((project, task), "")
+        if triage_ready() and rig_scout.is_bypass(text):
+            asked = rig_scout.TRIAGE_BYPASS
+        if triage_ready() and asked in (rig_scout.TRIAGE_BYPASS, rig_scout.TRIAGE_STAGED, rig_scout.TRIAGE_DIRECT):
+            # a staged task, or one that is small with a measurable check, needs no plan: a room starts on it as it is
+            # (the splitter's own `estimate` agrees: triage already applied the same rules); `scout: skip` is the owner's
+            # own request for that
+            if asked == rig_scout.TRIAGE_BYPASS:
+                say("  %s/%s: `scout: skip` in the task file - dispatched as written, no scout, no split"
+                    % (project, task))
+            if check_on_base(entry, state, live):
+                return entry
+            continue
         if scouting:
             action, extra, used = scout_step(project, task, text, root, state, live, called)
             called = called or used
@@ -1910,6 +2014,11 @@ def pick_after_split(candidates, state, live):
                 continue
             if action == "skip":
                 continue
+            if action == "old" and entry is promoted and live:
+                # its scout could not answer: it was put first only to be scouted, so it does not jump the queue of
+                # tasks a room can start on - the next tick retries it in its own place, by the splitter's old rules
+                say("  %s/%s: not scouted - it waits behind the tasks a room can start on" % (project, task))
+                continue
             forced = action == "split"
         if records is None:
             records = read_room_failures()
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
            sys.exit("%s: a hunk's context was found %d times (the live file is not origin/main at %s): %r"
                     % (path, len(where), BASE, old[:2]))
        lines[where[0]:where[0] + len(old)] = new
    return "\n".join(lines)


def md5_text(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read(path):
    return io.open(path, encoding="utf-8", newline="").read()


def write(real, text):
    """Write `text` at `real` in one step, after keeping the FIRST backup of what was there (a new file has none)."""
    os.makedirs(os.path.dirname(real), exist_ok=True)
    tmp = real + ".tmp-" + SLUG
    io.open(tmp, "w", encoding="utf-8", newline="").write(text)
    if os.path.exists(real):
        backup = real + ".bak-" + SLUG
        if not os.path.exists(backup):
            shutil.copy2(real, backup)
        shutil.copymode(real, tmp)
    else:
        os.chmod(tmp, 0o644)
    os.replace(tmp, real)


def hold_the_plan_lock(root):
    """The planner's own lock, held until this process ends: a model-plan run ends with a gateway reload, and a reload between
    two writes of this script would start a half-installed gateway. Exits with nothing written after LOCK_WAIT."""
    import fcntl
    path = root + PLAN_LOCK
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle = io.open(path, "w")
    waited = 0.0
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except OSError:
            if waited >= LOCK_WAIT:
                sys.exit("%s is held by a running model-plan (it takes up to 25 minutes): nothing was written; try again" % path)
            if not waited:
                print("waiting for %s (a model-plan run holds it) ..." % path)
            time.sleep(1.0)
            waited += 1.0


def rollback(root, apply):
    for _repo, (live, before, after, _py) in sorted(FILES.items()):
        real = root + live
        backup = real + ".bak-" + SLUG
        if before is None:
            ours = os.path.exists(real) and md5_text(read(real)) == after
            what = "remove the file this script added" if ours else "not ours or absent: nothing to undo"
            print("%s: %s" % (real, what if apply else "would " + what))
            if apply and ours:
                os.remove(real)
            continue
        what = "restore the backup" if os.path.exists(backup) else "no backup: nothing to undo"
        print("%s: %s" % (real, what if apply else "would " + what))
        if apply and os.path.exists(backup):
            shutil.copy2(backup, real)
    print(ROLLBACK_STEPS if apply else "\n(nothing was changed: add --apply)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="undo this install (with --apply)")
    args = ap.parse_args()
    root = args.root
    lock = hold_the_plan_lock(root) if (USE_LOCK and args.apply) else None       # noqa: F841 - held until this process ends
    if args.rollback:
        return rollback(root, args.apply)
    hunks = split_diff(DIFF)
    plan, drift = [], []
    for repo, (live, before, after, is_python) in sorted(FILES.items()):
        real = root + live
        if not os.path.exists(real) and before is None:
            new = "\n".join(t for op, t in hunks[repo][0] if op == "+") + "\n"
            if md5_text(new) != after:
                drift.append("%s: the patch gives md5 %s, not the repo's %s" % (real, md5_text(new), after))
            else:
                if is_python:
                    ast.parse(new)
                plan.append((real, new))
                print("%s: absent, will be added" % real)
            continue
        if not os.path.exists(real):
            drift.append("%s does not exist - this is not the host this change was written for" % real)
            continue
        text = read(real)
        have = md5_text(text)
        if have == after:
            print("%s: already installed (md5 %s)" % (real, have))
        elif have in PREREQ.get(live, {}):
            drift.append("%s: %s" % (real, PREREQ[live][have]))
        elif have != before:
            drift.append("%s: md5 %s is neither origin/main at %s (%s) nor the installed file (%s)" % (real, have, BASE, before, after))
        else:
            new = patch_text(text, hunks[repo], real)
            if md5_text(new) != after:
                drift.append("%s: the patch gives md5 %s, not the repo's %s" % (real, md5_text(new), after))
            else:
                if is_python:
                    ast.parse(new)
                plan.append((real, new))
                print("%s: md5 %s = origin/main at %s" % (real, have, BASE))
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
            print("%s: would be %s" % (real, "added" if not os.path.exists(real) else "patched"))
        else:
            existed = os.path.exists(real)
            write(real, new)
            print("%s: %s" % (real, ("patched (first backup %s.bak-%s)" % (real, SLUG)) if existed else "added"))
    print(STEPS if args.apply else "\n(nothing was written: add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
