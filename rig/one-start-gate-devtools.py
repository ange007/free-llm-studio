#!/usr/bin/env python3
"""One gate for every start and resume of a room (LXC 109): review-server, rig-autodispatch and room-outcome-audit. On 2026-10-04 at 22:20
rig-autodispatch printed "lanes in use: 7 of 2" with `rooms.max_running` = 2: a lane hold had parked the rooms, and when the lane came
back canvas-lane-follow's `run` (through the panel) and the bridge's resumes put them all back to work in one second, none of them asking
anyone. Two of the seven worked one task. The rule is now one function, rigcore.common.places.admit, asked by the dispatch endpoint, by the
panel's `run` and `continue` (which canvas-lane-follow and room-outcome-audit resume through), by a new panel action `admit` that
room-outcome-audit asks before waking a room itself, and by rig-autodispatch for its own lane count (`lanes_of`, so the reviewer rooms are
counted by the registry setting `rooms.count_reviewers`, not by code).

INSTALL ORDER: the rigcore half first - `devtools-stacks/rig-core/install --ref <sha>` (rigcore/admission.py, places.admit, the new setting;
it restarts the bridge) - THEN this script, at once: a rigcore with `admit` and a rig-autodispatch that still calls the removed `verdict`
fails each tick until this runs (nothing is dispatched meanwhile, which is the safe side), and the running review-server keeps its old
modules until it is restarted. After `--apply`: `systemctl restart review-server`. goal-watch and the bridge are in the rigcore install.

Patches only the files listed in FILES, each as a unified diff against origin/main at BASE applied by exact context. A file is touched
only when its live md5 is exactly the 'from' md5 (the live file, equal to origin/main at BASE - measured on the devtools host (LXC 109) on
2026-10-04); the 'to' md5 means "already installed"; anything else is drift and NOTHING is written. The patched text must come out with the
'to' md5 (the repo's file) before it is written. A first backup `.bak-one-start-gate` is kept beside each file; --rollback restores them.
Writes only with --apply.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply]
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import sys

SLUG = "one-start-gate"
BASE = "edc5fe2"
# repo path -> (live path, md5 'from' = the live file now, None for a NEW file, md5 'to' = the repo's file after this change, python?)
FILES = {
    'devtools-stacks/host-scripts/review-server': ('/usr/local/bin/review-server', '7bbff15f8577e3d499e34a17745abf6b', 'd4e4733b4743591b18e0b5b3bf6a1eee', True),
    'devtools-stacks/host-scripts/rig-autodispatch': ('/usr/local/bin/rig-autodispatch', 'f139541793cdf4522fdff45750566799', 'ea338c9173f4b9be5300676242738ce0', True),
    'devtools-stacks/host-scripts/room-outcome-audit': ('/usr/local/bin/room-outcome-audit', '839e17011623a291f7ae34673213be66', '8420ccc683d39f00c0721db61d68227f', True),
}
# live path -> {md5 of a live file that is a known EARLIER state: the message that says what to install first}
PREREQ = {}
# the rigcore half this script depends on: a live package without it cannot answer `places.admit`
RIGCORE_MODULE = "/usr/local/lib/free-llm/rigcore/admission.py"

STEPS = """
Installed. Now:
  1. systemctl restart review-server            (the panel's run / continue / admit and the dispatch guard load now)
  2. journalctl -u rig-autodispatch --since "-4min" --no-pager | grep -E "lanes in use|Traceback"
       want: no Traceback; "lanes in use: N of 2" with N <= 2 once the rooms parked before this install are done.
  3. a resume the gate refuses answers HTTP 409 with `code` (full | on_it | limit | unsafe); canvas-lane-follow and room-outcome-audit
     print it as "not resumed: ..." and try again on their next timer - nothing is spent on a refused resume.
Rollback:  python3 this.py --rollback --apply, then systemctl restart review-server (and rig-core/install --ref <old sha> for the rigcore half).
"""
ROLLBACK_STEPS = """
Rolled back. systemctl restart review-server; the next tick runs the old rig-autodispatch again (it needs the OLD rigcore: roll that back with rig-core/install --ref <old sha>).
"""

DIFF = r'''diff --git a/devtools-stacks/host-scripts/review-server b/devtools-stacks/host-scripts/review-server
index d6b9ba3..b518444 100644
--- a/devtools-stacks/host-scripts/review-server
+++ b/devtools-stacks/host-scripts/review-server
@@ -657,6 +657,61 @@ def dispatch_room_holds(status, cid, updated_at, merged=False):
     return _places.room_holds(status, merged, status == "paused" and dispatch_paused_is_stale(cid, updated_at))
 
 
+# The panel's side of the one start/resume gate (the rule is rigcore.common.places.admit, the bridge's side is
+# rigcore.admission). `run` and `continue` are resumes, and canvas-lane-follow and room-outcome-audit resume through
+# them: when a lane hold ended, all seven rooms it had parked came back in one second (2026-10-04, "lanes in use: 7
+# of 2"). The canvas shows a resumed room as running only some time later, so a room resumed here counts as a lane
+# for ADMIT_GRANT_S - the next request in the same burst must see it.
+ADMIT_GRANT_S = 120
+_ADMIT_GRANTS = {}                                    # cid -> until
+
+
+def admit_room(projects, task, replaces="", reviewer=False, owner=False, recommended_cid="", items=None):
+    """None when a room may start or resume now, else places.admit's refusal dict plus `error` (one English sentence).
+    A canvas that cannot be read refuses nothing: the call that follows needs the same canvas and fails by itself."""
+    if items is None:
+        try:
+            items = canvas("/api/conversations/search?limit=100", timeout=45).get("items") or []
+        except Exception:                                          # noqa: BLE001
+            return None
+    now = time.time()
+    for key in [k for k, until in _ADMIT_GRANTS.items() if until <= now]:
+        _ADMIT_GRANTS.pop(key, None)
+    rows = []
+    for room in items:
+        cid = str(room.get("id") or "")
+        status = str(room.get("execution_status") or "")
+        row = _places.room_row(room, status == "paused" and dispatch_paused_is_stale(
+            cid, str(room.get("updated_at") or room.get("created_at") or "")))
+        if cid in _ADMIT_GRANTS:
+            row.update(lane=True, holds=True)
+        if recommended_cid and row["task"] == task and cid[:8] != recommended_cid:
+            row["holds"] = False                       # superseded: not this task's recommended attempt
+        rows.append(row)
+    refusal = _places.admit(rows, projects, task, rig_settings.projects(), rig_settings.get("rooms.max_running"),
+                            rig_settings.get("rooms.count_reviewers"), replaces=replaces, reviewer=reviewer, owner=owner)
+    if not refusal:
+        return None
+    named, code, first = _places.named(refusal), refusal["code"], refusal["rooms"][0]
+    if code == "full":
+        refusal["error"] = "the rig's lanes are full: %d of %d are working (%s)" % (len(refusal["rooms"]), refusal["limit"], named)
+    elif code == "on_it":
+        refusal["error"] = "room %s is already on it (%s)" % (str(first["cid"])[:8], first["status"])
+    elif code == "limit":
+        refusal["error"] = "room(s) %s already working in %s (limit %d)" % (named, refusal["project"], refusal["limit"])
+    else:
+        refusal["error"] = ("room %s is already working in %s (%s) - not marked parallel-safe"
+                            % (str(first["cid"])[:8], refusal["project"], first["status"]))
+    return refusal
+
+
+def admit_existing_room(cid, info):
+    """admit_room for a room that exists (`info` is its canvas record): the question `run` and `continue` ask."""
+    tags = info.get("tags") or {}
+    projects = [p for p in str(tags.get("projects") or tags.get("project") or "").split(",") if p]
+    return admit_room(projects, str(tags.get("task") or ""), replaces=cid, reviewer=bool(tags.get("reviewof")))
+
+
 # rig-autodispatch-2026-09-27-a-project-can-run-rooms-in-parallel: a path a task file names, always
 # backtick-quoted and always with a slash - the convention every task file on this rig already writes
 # paths in (`devtools-stacks/host-scripts/rig-autodispatch`, `docs/contract.md`, ...). Only this counts
@@ -5962,7 +6017,7 @@ def dispatch_project_guard(project, task, recommended_cid=""):
     a room that changed state a second ago must be seen as it is now).
     """
     try:
-        items = canvas("/api/conversations/search?limit=40", timeout=45).get("items") or []
+        items = canvas("/api/conversations/search?limit=100", timeout=45).get("items") or []
     except Exception:                                              # noqa: BLE001 - cannot see: refuse nothing
         return None                                                # here; the task-row hygiene check still ran
     holding = []
@@ -5982,20 +6037,13 @@ def dispatch_project_guard(project, task, recommended_cid=""):
             continue                        # superseded: not this task's recommended attempt
         holding.append(entry)
 
-    # The count and the limit are rigcore.common.places.verdict - the one rule every start and resume obeys.
-    limit, safe = rig_settings.project_entry(project)[1:]
-    refusal = _places.verdict(holding, task, limit, safe)
+    # The lanes and the project's places are rigcore.common.places.admit - the one rule every start and resume obeys.
+    refusal = admit_room([project], task, recommended_cid=recommended_cid, items=items)
     if refusal:
         first = refusal["rooms"][0]
-        blocked_by = {"project": project, "task": task, "cid": first["cid8"], "status": first["status"]}
-        if refusal["code"] == "on_it":
-            return {"ok": False, "error": "room %s is already on it (%s)" % (first["cid8"], first["status"]),
-                    "blocked_by": blocked_by}
-        if refusal["code"] == "limit":
-            return {"ok": False, "error": "room(s) %s already working in %s (limit %d)"
-                    % (_places.named(refusal), project, limit), "blocked_by": blocked_by}
-        return {"ok": False, "error": ("room %s is already working in %s (%s) - not marked parallel-safe"
-                                       % (first["cid8"], project, first["status"])), "blocked_by": blocked_by}
+        return {"ok": False, "error": refusal["error"],
+                "blocked_by": {"project": project, "task": task, "cid": str(first["cid"])[:8],
+                               "status": first["status"]}}
     if not holding:
         return None
     named = ", ".join(entry["cid8"] for entry in holding)
@@ -8395,6 +8443,14 @@ class Handler(BaseHTTPRequestHandler):
                                        "this room's own conversation is gone - the task's own later "
                                        "attempt is %s; act there instead" % latest[:8]}, 409)
                 return self._json({"ok": False, "error": "this room's own conversation is gone"}, 409)
+            if action in ("run", "continue", "admit") and status not in ROOM_BUSY and not (
+                    action == "run" and status not in ("error", "stuck", "idle", "paused", "")):
+                # A resume is a start: lanes and places, the same gate as a dispatch. `admit` only asks.
+                refusal = admit_existing_room(cid, info)
+                if refusal:
+                    return self._json({"ok": False, "error": refusal["error"], "code": refusal["code"]}, 409)
+            if action == "admit":
+                return self._json({"ok": True})
             held = lane_pause() if action == "run" else {}
             if held:
                 left = int((int(held["until"]) - time.time()) // 60)
@@ -8417,6 +8473,7 @@ class Handler(BaseHTTPRequestHandler):
                                                      data=b"{}", method="POST",
                                                      headers={"Content-Type": "application/json"})
                     with urllib.request.urlopen(request, timeout=180) as response:
+                        _ADMIT_GRANTS[cid] = time.time() + ADMIT_GRANT_S
                         note_action("room run", cid, response.status, caller=caller)
                         # A person resuming the room answers the "needs a person" the audit was asking
                         # for, so the mark stops standing. If this run also ends empty the audit marks
@@ -8503,6 +8560,7 @@ class Handler(BaseHTTPRequestHandler):
                                                      data=body, method="POST",
                                                      headers={"Content-Type": "application/json"})
                     with urllib.request.urlopen(request, timeout=180) as response:
+                        _ADMIT_GRANTS[cid] = time.time() + ADMIT_GRANT_S
                         note_action("room continue", cid, "%s steps=%d" % (response.status, steps),
                                    caller=caller)
                         cleared = clear_audit_mark(cid, str((info.get("tags") or {}).get("task") or ""))
@@ -8566,7 +8624,7 @@ class Handler(BaseHTTPRequestHandler):
                 return self._json({"ok": True, "branch": branch})
             return self._json({"ok": False,
                                "error": "action must be run, stop, delete, review, continue, "
-                                        "requeue or abandon"}, 400)  # a-room-that-runs-out-of-steps-can-be-given-more
+                                        "requeue, abandon or admit"}, 400)  # a-room-that-runs-out-of-steps-can-be-given-more
 
         if parts.path == "/api/ask":
             # The panel answers a room's question: it leaves `<cid>.ask.json` for the bridge, which delivers it the
diff --git a/devtools-stacks/host-scripts/rig-autodispatch b/devtools-stacks/host-scripts/rig-autodispatch
index ae00502..7e0e243 100644
--- a/devtools-stacks/host-scripts/rig-autodispatch
+++ b/devtools-stacks/host-scripts/rig-autodispatch
@@ -1634,11 +1634,13 @@ def project_usable(project, busy_rooms, troubled_projects, state, policy=None):
     holding = busy_rooms.get(project) or []
     if holding:
         policy = _settings.projects() if policy is None else policy
-        # rigcore.common.places counts a task's attempts (a paused room and its heir) as one place and decides
-        # against the limit - the same rule the dispatch endpoint and the bridge's fix rounds use. The sentence
-        # names one room per place, so the panel's "N of limit" is the number of places, never of rooms.
+        # rigcore.common.places.admit counts a task's attempts (a paused room and its heir) as one place and decides
+        # against the limit - the same rule the dispatch endpoint, the panel's resumes and the bridge's fix rounds use.
+        # The sentence names one room per place, so the panel's "N of limit" is the number of places, never of rooms.
+        # `max_running=None`: this asks about the project only; the lanes are counted once, below, by the same function.
         limit, safe = _places.parallel_of(policy.get(project))
-        refusal = _places.verdict(holding, "", limit, safe)
+        refusal = _places.admit([{"cid": h["cid"], "task": h.get("task") or "", "projects": [project], "holds": True,
+                                  "lane": False, "reviewer": False} for h in holding], [project], "", policy, None)
         if refusal and refusal["code"] == "limit":
             return False, "room(s) %s working there (limit %d)" % (_places.named(refusal), limit), "held"
         if refusal:
@@ -2283,8 +2285,7 @@ def run(force_dry):
     # LANE_STATES and stuck_still_calling(). Stale/runaway rooms (item 3) are read off the same pass,
     # since every row needed for it is already in hand.
     stuck_watch = state.setdefault("stuck_watch", {})
-    seen_cids, lane_named, stale = set(), [], []
-    active = 0
+    seen_cids, stale, lane_rows = set(), [], []
     for room in (rooms.get("rows") or []):
         cid = str(room.get("cid") or "")
         if not cid:
@@ -2298,9 +2299,8 @@ def run(force_dry):
         elif status == "stuck":
             using_lane, lane_why = stuck_still_calling(
                 cid, int(room.get("calls") or 0), str(room.get("updated") or ""), stuck_watch)
-        if using_lane:
-            active += 1
-            lane_named.append("%s on %s (%s)" % (cid[:8], project, lane_why))
+        lane_rows.append({"cid": cid, "lane": using_lane, "why": lane_why, "project": project,
+                          "reviewer": bool(room.get("review_of")) or str(room.get("kind") or "") == "review"})
         flagged, why_stale = stale_room(room)
         if flagged:
             stale.append((cid, project, why_stale))
@@ -2311,7 +2311,10 @@ def run(force_dry):
         if cid not in seen_cids:
             stuck_watch.pop(cid, None)
 
-    max_active = _settings.get("rooms.max_running")
+    max_active, count_reviewers = _settings.get("rooms.max_running"), _settings.get("rooms.count_reviewers")
+    counted = _places.lanes_of(lane_rows, count_reviewers)          # the one count `places.admit` compares with the limit
+    active = len(counted)
+    lane_named = ["%s on %s (%s)" % (r["cid"][:8], r["project"], r["why"]) for r in counted]
     _LAST.update(active=active, max_active=max_active)
     say("lanes in use: %d of %d%s" % (
         active, max_active, (" (%s)" % ", ".join(lane_named)) if lane_named else ""))
@@ -2358,7 +2361,7 @@ def run(force_dry):
     # pick - never printed on the busy tick this rig spends most of its time on (two reviewer rooms is the
     # normal state, not the exception). Every read below this point was already being paid for on every
     # *other* tick, so doing it here too is the "cheap" the filed task asked for, not a new cost.
-    fleet_full = active >= max_active
+    fleet_full = bool(_places.admit(lane_rows, [], "", {}, max_active, count_reviewers))
 
     try:
         tasks = panel_get("/api/dash/tasks")
diff --git a/devtools-stacks/host-scripts/room-outcome-audit b/devtools-stacks/host-scripts/room-outcome-audit
index eeaf498..ef80323 100755
--- a/devtools-stacks/host-scripts/room-outcome-audit
+++ b/devtools-stacks/host-scripts/room-outcome-audit
@@ -447,11 +447,27 @@ def looks_like_a_question(closing):
     return text.endswith("?") or any(phrase in text for phrase in ASKING)
 
 
+def panel_admits(cid):
+    """(True, "") when the panel's gate - the one every start and resume obeys (`admit_room` in review-server) - lets
+    this room work now, else (False, why). Asked before waking a room straight through the canvas."""
+    body = json.dumps({"action": "admit", "cid": cid}).encode()
+    request = urllib.request.Request(PANEL + "/api/dash/room", data=body, method="POST", headers=panel_headers())
+    try:
+        with urllib.request.urlopen(request, timeout=60):
+            return True, ""
+    except Exception as error:                                    # noqa: BLE001
+        return False, panel_reason(error)[:160]
+
+
 def answer_once(cid, known):
     """Send the one answer nobody else is going to send, and run the room again."""
     asked = known.setdefault("answered", {})
     if asked.get(cid):
         return False
+    ok, why = panel_admits(cid)
+    if not ok:
+        say("  %s waits to be answered: %s" % (cid[:8], why))
+        return False
     try:
         call(CANVAS + "/api/conversations/%s/events" % cid, "POST",
              {"role": "user", "content": [{"type": "text", "text": ANSWERED}]}, timeout=180)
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
    if args.rollback:
        return rollback(root, args.apply)
    hunks = split_diff(DIFF)
    plan, drift = [], []
    if not os.path.exists(root + RIGCORE_MODULE):
        drift.append("%s is missing: the rigcore half goes first (devtools-stacks/rig-core/install --ref <sha>); these scripts "
                     "call rigcore.common.places.admit, which an older rigcore does not have" % (root + RIGCORE_MODULE))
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
