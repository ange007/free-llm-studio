#!/usr/bin/env python3
"""A refusal nobody can clear ends (LXC 109): rig-autodispatch, and the two panel files that word it. A dispatch tick on 2026-10-04
21:20 said "40 open task(s) ... 0 eligible, 34 held, 2 excluded by an uncleared room-outcome-audit mark" and, with free places, nothing
could start: one errored room that canvas had called `retryable: false` (room-outcome-audit reports those once and never resumes
them) shut libs/@foundation for good; audit marks stood for ever once their one automatic re-admission was spent - which a mere
LISTING of the pool spent - so kontrl-e2e-61 and kontrl-ts-16e sat 20 days under "a second empty run wants a person". The rule is now one
module (rigcore.common.stale): an errored room holds its project only while something can still recover it (at most 6 h), and an audit
mark lapses when its task file is edited or after 72 h, twice as long for each further empty run, at most 14 days. The panel prints the
rule beside the card (cards.js) and, per hold, the action that lifts it (now.html, from rigcore.panel.holds).

INSTALL ORDER: the rigcore half first - `devtools-stacks/rig-core/install --ref <sha>` (it carries rigcore/common/stale.py and the
panel modules, and restarts review-server) - THEN this script. This script's rig-autodispatch imports rigcore.common.stale at the top: on
a host whose rigcore is older it fails at import (the next tick prints a traceback), so the first run here checks that the installed rigcore
has the module and stops without writing when it does not.

Patches only the files listed in FILES, each as a unified diff against origin/main at BASE applied by exact context. A file is touched
only when its live md5 is exactly the 'from' md5 (the live file, equal to origin/main at BASE - measured on the devtools host (LXC 109) on
2026-10-04); the 'to' md5 means "already installed"; anything else is drift and NOTHING is written. The patched text must come out with the
'to' md5 (the repo's file) before it is written. A first backup `.bak-a-stale-refusal-ends` is kept beside each file; --rollback restores
them. Writes only with --apply. rig-autodispatch runs from a timer and picks the change up on the next tick; the pages are read on every
request. No restart.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply]
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import sys

SLUG = "a-stale-refusal-ends"
BASE = "002f1f1"
# repo path -> (live path, md5 'from' = the live file now, None for a NEW file, md5 'to' = the repo's file after this change, python?)
FILES = {
    'devtools-stacks/host-scripts/rig-autodispatch': ('/usr/local/bin/rig-autodispatch', '54c11030f87b037c6875dc4a9a6360d8', 'f139541793cdf4522fdff45750566799', True),
    'devtools-stacks/review-panel/cards.js': ('/usr/local/share/review-panel/cards.js', '96180b33f81da85a2facc5ae9a62c11a', 'b30163aabe61e6516382307c77493575', False),
    'devtools-stacks/review-panel/pages/now.html': ('/usr/local/share/review-panel/pages/now.html', 'f5a60631e8527291bfa2b039a1afed08', '590b25a67c14968fa5766522d2bc64c0', False),
}
# live path -> {md5 of a live file that is a known EARLIER state: the message that says what to install first}
PREREQ = {}
# the rigcore half this script depends on: a live package without it makes rig-autodispatch fail at import
RIGCORE_MODULE = "/usr/local/lib/free-llm/rigcore/common/stale.py"

STEPS = """
Installed. Nothing to restart: the timer runs rig-autodispatch every 3 minutes. Check:
  1. journalctl -u rig-autodispatch --since "-4min" --no-pager | grep -E "errored rooms not holding|rooms left in error|Traceback"
       want: no Traceback; a room nothing can resume is named in `errored rooms not holding their project`, not in `rooms left in error`.
  2. journalctl -u rig-autodispatch --since "-4min" --no-pager | grep "tried again on"
       want: each audit-held task names the UTC time it is tried again (a first mark: 72 h after it; each further empty run doubles that).
  3. /state: python3 -c 'import json;print(json.load(open("/var/lib/rig-autodispatch/state.json"))["audit_expiry"])'  - each entry now carries `n`.
  4. the Now page's held list prints an action after each reason (`→ ...`); Потребує мене carries the errored room and the confirmation wait.
Rollback:  python3 this.py --rollback --apply   (no restart needed).
"""
ROLLBACK_STEPS = """
Rolled back. Next tick runs the old rig-autodispatch again; rolling the rigcore half back is rig-core/install --ref <old sha>.
(The old script reads `audit_expiry` entries as spent grants; the `n` this version added is ignored by it.)
"""

DIFF = r'''diff --git a/devtools-stacks/host-scripts/rig-autodispatch b/devtools-stacks/host-scripts/rig-autodispatch
index bfd01e5..ae00502 100644
--- a/devtools-stacks/host-scripts/rig-autodispatch
+++ b/devtools-stacks/host-scripts/rig-autodispatch
@@ -52,9 +52,10 @@ but until now nothing ever cleared that refusal, so the eligible pool could only
 the-eligible-pool-only-ever-shrinks.md). The clearing signal is a `cleared_on:` line in the task file's own
 front matter - a person edits the file they were already reading, the same way `blocked_on:` already works
 - dated so it only clears the mark it was written against: `room-outcome-audit` timestamps every mark it
-writes, and a `cleared_on:` older than that timestamp does not count. No mark ages out on a clock; a task
-that fails again after being cleared gets a fresh, later mark and goes right back to refusing until cleared
-again. A dispatch onto a re-admitted task says so on its own line and tells `rig-notify`, marked and dated,
+writes, and a `cleared_on:` older than that timestamp does not count. A mark also lapses by itself, by the one
+rule in rigcore.common.stale: when the task file is edited after it, or after 72 h (twice as long for each further
+empty run, at most 14 days). A task that fails again after being cleared gets a fresh, later mark and goes right
+back to refusing until cleared, edited or waited out again. A dispatch onto a re-admitted task says so on its own line and tells `rig-notify`, marked and dated,
 same as every other automated action here - never a silent second try at a task already called hopeless
 once. Every run also prints how big the eligible pool is and what is holding the rest of it back
 (held / audit-excluded / other), which is the count that filed task asked for and this never had before.
@@ -103,6 +104,7 @@ if "/usr/local/lib/free-llm" not in sys.path:
     sys.path.append("/usr/local/lib/free-llm")
 import rigcore.common.places as _places  # noqa: E402
 import rigcore.common.settings as _settings  # noqa: E402
+import rigcore.common.stale as _stale  # noqa: E402
 
 sys.path.insert(0, "/usr/local/lib/free-llm")
 try:
@@ -338,8 +340,10 @@ BUSY_STATES = ("running", "idle", "paused", "stuck", "waiting_for_confirmation")
 # the one lane the project has. Measured while this was being written - `ec726fc7` on `vicus` went from
 # `running` to `error` between two runs of this script, and the endpoint's own rule (which counts only
 # BUSY_STATES) would have let a second vicus room straight in. A person can still dispatch there from the
-# panel; this is the "a project whose last room ended badly cools off" rule, and the cool-off ends when
-# the audit or a person resolves that room rather than after a fixed number of hours.
+# panel; this is the "a project whose last room ended badly cools off" rule. The cool-off used to end only when
+# the audit or a person resolved that room - and for a room canvas calls not retryable the audit only reports once, so on
+# 2026-10-04 one such room shut libs/@foundation (5 tasks) for good. It now ends by rigcore.common.stale: while the rig can
+# still recover the room, and at most ERROR_HOLD_H hours after its last event.
 TROUBLED_STATES = ("error",)
 
 # `BUSY_STATES` answers "does a room hold its project" (item 1, unchanged) - it does not answer "does a
@@ -367,7 +371,7 @@ REFUSAL_CODES = (("the switch is off", "switch_off"), ("the failure breaker", "b
 # first needle found in the sentence `project_usable()` / `judge_task()` returned. Every sentence they can return has one;
 # a sentence none matches is written with no code and the panel shows its raw text.
 HOLD_CODES = (("this rig's own repository", "own_repo"), ("not marked parallel-safe", "project_busy_unsafe"),
-              ("working there (limit", "project_busy"), ("ended in error and nothing has resolved", "project_error"),
+              ("working there (limit", "project_busy"), ("there ended in error", "project_error"),
               ("project-caused-refused", "project_backoff"), ("not a git repository", "no_git"),
               ("git will not answer", "git_error"), ("no commit to branch from", "no_commit"),
               (" is on it", "room_on_it"), ("left the file untouched", "audit_empty"),
@@ -799,32 +803,26 @@ def resolve_audit_mark(project, row, marks):
     return ("empty" if ahead == 0 else "committed_no_writeup"), branch
 
 
-# rig-autodispatch-2026-09-28-an-unknown-mark-holds-a-task-forever: an `empty` or `unknown` mark used to
-# exclude a task until a person wrote `cleared_on:` by hand - forever, even for a mark nobody had ever
-# actually looked at. Measured live, 2026-09-28 ~01:00 UTC: 12+ tasks held on exactly this - pie-js-02,
-# 04, 14, 15, 16, 17; kontrl-e2e-61, kontrl-ts-16e; foundation-assets-13, foundation-test-11; vicus-arch-
-# 46, vicus-e2e-60; poster-gen-01 - every one of them a room long gone, so `room-outcome-audit`'s own
-# `kind` migration (worktree registry, `find_branch_for_cid()`) had nothing left to read and wrote
-# `unknown`. `room-outcome-audit --reclassify-unknown-marks` (own file) now resolves most of those off
-# the task's naming rule instead, but a resolved mark can still read `empty` - a legitimate answer that
-# would otherwise go on excluding the task exactly as before. A mark past AUDIT_MARK_EXPIRY_H old gets
-# one automatic re-admission, once per *task* (not per mark, so the fresh room's own result right after
-# does not get a second free pass) - recorded in `state["audit_expiry"]`, which is what a second empty or
-# unknown run after it checks: with the grant already spent, it excludes the task again, unconditionally,
-# same as before - the existing, person-only `cleared_on:` rule.
-AUDIT_MARK_EXPIRY_H = float(os.environ.get("AUTODISPATCH_AUDIT_MARK_EXPIRY_H", "72"))
+# When an `empty`/`unknown` audit mark stops excluding a task is one rule, rigcore.common.stale (shown beside the card on the panel):
+# the task file was edited after the mark, or the mark has stood for `audit_wait_h(n)` hours - 72 for a task's first mark, twice as
+# long for every further empty run, at most 14 days - or a person dated `cleared_on:` (below). It replaces the one automatic
+# re-admission per task (rig-autodispatch-2026-09-28), which was spent the moment a task was merely LISTED: one tick burned the
+# grant of 16 tasks at once, only the one it dispatched got its run, and the rest were shut for good ("a second empty run wants a
+# person") - measured 2026-10-04, kontrl-e2e-61 and kontrl-ts-16e shut for 20 days. `state["audit_expiry"]` now only counts the
+# marks a task has collected, and counting is idempotent: it goes up only when the mark itself is a new one.
 
 
-def audit_expiry_spent(state, task):
-    """Whether `task` has already used its one automatic re-admission over a stale empty/unknown mark."""
-    return task in (state.get("audit_expiry") or {})
-
-
-def spend_audit_expiry(state, task, mark_at):
-    """Records that `task` has just used its one automatic re-admission, so a later empty/unknown mark
-    (this run or a future tick) excludes it again the ordinary way. `mark_at` is kept only for the state
-    file's own record of which mark this was granted over - nothing here reads it back."""
-    state.setdefault("audit_expiry", {})[task] = {"at": time.time(), "mark_at": mark_at}
+def note_audit_mark(state, task, mark_at):
+    """How many audit marks `task` has collected, `mark_at` being the latest one's time; remembered in `state["audit_expiry"]`.
+    An entry written by the old rule (a spent grant, no `n`) counts as one mark: the grant was for the mark it names."""
+    book = state.setdefault("audit_expiry", {})
+    entry = book.get(task) or {}
+    marks = int(entry.get("n") or (1 if entry else 0))
+    new = not entry or float(entry.get("mark_at") or 0) != float(mark_at or 0)
+    marks += 1 if new else 0
+    if new:
+        book[task] = {"n": marks, "mark_at": mark_at, "at": time.time()}
+    return marks
 
 
 # A person's own signal that they have looked at a task a room already failed, dated so it can be checked
@@ -1492,25 +1490,28 @@ def judge_task(project, row, audit, recent, state, holding=None):
             # real commits is not "produced nothing", it is in review, and everything below this block
             # (the same-task cool-off, room_still_holds already checked above, ...) decides it instead.
             mark_kind, mark_branch = resolve_audit_mark(project, row, seen["marks"])
-            age_h = (time.time() - (seen.get("at") or 0)) / 3600.0
-            if (mark_kind in ("empty", "unknown") and age_h > AUDIT_MARK_EXPIRY_H
-                    and not audit_expiry_spent(state, task)):
-                # rig-autodispatch-2026-09-28-an-unknown-mark-holds-a-task-forever: one automatic
-                # re-admission per task, spent here so a second stale mark after this one excludes the
-                # task the ordinary way - see AUDIT_MARK_EXPIRY_H's own comment above.
-                spend_audit_expiry(state, task, seen["at"])
+            lapse, retry = "", ""
+            if mark_kind in ("empty", "unknown"):
+                marks = note_audit_mark(state, task, seen["at"])
+                try:
+                    mtime = os.path.getmtime(os.path.join(PROJECTS_ROOT, project, "docs", "TASKS", task + ".md"))
+                except OSError:
+                    mtime = None
+                lapse = _stale.audit_lapse(seen["at"], marks, mtime)
+                retry = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(_stale.audit_retry_at(seen["at"], marks)))
+            if lapse:
                 row["_readmitted"] = (
-                    "a %s room-outcome-audit mark %.1f d old got its one automatic re-admission "
-                    "(rig-autodispatch-2026-09-28, %.0f h) - a second %s mark after this excludes it "
-                    "again, for a person" % (mark_kind, age_h / 24.0, AUDIT_MARK_EXPIRY_H, mark_kind))
+                    "a %s room-outcome-audit mark from %s lapsed (%s: rigcore.common.stale)" % (
+                        mark_kind, time.strftime("%Y-%m-%d", time.gmtime(seen["at"])) if seen["at"] else "before marks were dated",
+                        "the task file was edited since" if lapse == "edited" else "it stood its wait"))
             elif mark_kind == "empty":
-                return False, ("a room has already worked it and left the file untouched (%s) - "
-                               "room-outcome-audit's own rule is that a second empty run wants a person"
-                               % ", ".join(seen["labels"])), "audit"
+                return False, ("a room has already worked it and left the file untouched (%s) - it is tried again on %s "
+                               "(%d h after the mark, longer for each further empty run) or as soon as the task file is edited"
+                               % (", ".join(seen["labels"]), retry, _stale.audit_wait_h(marks))), "audit"
             elif mark_kind == "unknown":
                 return False, ("a room already worked it and neither room-outcome-audit's mark nor a "
-                               "live read of %s says whether it holds commits (%s) - held until that is "
-                               "known" % (mark_branch or "its branch", ", ".join(seen["labels"]))), "audit"
+                               "live read of %s says whether it holds commits (%s) - tried again on %s or when the "
+                               "task file is edited" % (mark_branch or "its branch", ", ".join(seen["labels"]), retry)), "audit"
             # mark_kind == "committed_no_writeup": the room delivered - falls through to the ordinary
             # checks below rather than being excluded here.
         else:
@@ -1645,9 +1646,10 @@ def project_usable(project, busy_rooms, troubled_projects, state, policy=None):
         # under the limit and parallel-safe: judge_task() still has to clear each candidate task's own
         # evidence paths against `holding`'s branches before it is actually eligible.
     if project in troubled_projects:
-        return False, ("room %s there ended in error and nothing has resolved it yet - what happens to a "
-                       "failed room is room-outcome-audit's call or a person's, not this one's"
-                       % troubled_projects[project]), "held"
+        hold = troubled_projects[project]
+        return False, ("room %s there ended in error and may still be recovered by the rig; it stops holding the project in "
+                       "%.1f h (rigcore.common.stale), after which its task is a card for a person"
+                       % (hold["cid"], hold["left"])), "held"
     backoff = (state.get("project_backoff") or {}).get(project) or {}
     minutes = float(backoff.get("minutes") or 0)
     since = float(backoff.get("at") or 0)
@@ -2066,6 +2068,36 @@ def stale_room(row):
 
 # ───────────────────────────── the run ─────────────────────────────
 
+def project_locks(rows):
+    """`(busy, troubled, released_pauses, released_errors)` out of the panel's room rows: `busy` is `{project: [{cid, branch,
+    workdir, task}]}` for every room holding its project, `troubled` `{project: {cid, left}}` for a project an errored room still
+    holds (`left` hours, rigcore.common.stale), the two lists the rooms that no longer hold theirs, as `cid on project`."""
+    busy, troubled, released_pauses, released_errors = {}, {}, [], []
+    for room in rows:
+        status = str(room.get("status") or "")
+        project, cid8 = str(room.get("project") or ""), str(room.get("cid") or "")[:8]
+        # a-stale-pause-releases-its-project: a paused room whose work moved to an heir, or that has been
+        # silent for PAUSED_HOLD_H, is nobody's work in progress - it must not hold the project for days
+        # (dd27b3bd held vicus from 2026-09-24; ea78bf37 held pie-js after handing over to 61d5eee1).
+        if status == "paused" and project and paused_is_stale(room):
+            released_pauses.append("%s on %s" % (cid8, project))
+            continue
+        if status in BUSY_STATES and project:
+            busy.setdefault(project, []).append(
+                {"cid": cid8, "branch": str(room.get("branch") or ""),
+                 "workdir": str(room.get("workdir") or ""), "task": str(room.get("task") or "")})
+        elif status in TROUBLED_STATES and project:
+            # rigcore.common.stale: an errored room holds its project only while something can still recover it - a
+            # room nothing can resume (canvas: not retryable) or one nobody did in ERROR_HOLD_H hours holds nothing, and
+            # its task is a card on the panel instead. Without that bound one such room shut a whole project for good.
+            left = _stale.error_hold_left_h(room)
+            if left <= 0:
+                released_errors.append("%s on %s" % (cid8, project))
+            elif project not in troubled:
+                troubled[project] = {"cid": cid8, "left": min(left, _stale.ERROR_HOLD_H)}
+    return busy, troubled, released_pauses, released_errors
+
+
 def run(force_dry):
     state = read_state()
     state.setdefault("told", {})
@@ -2229,24 +2261,11 @@ def run(force_dry):
     # run-rooms-in-parallel: `busy_projects` is no longer one cid per project - it is every room holding
     # it, each with its own branch, so project_usable()/judge_task() can count against a project's own
     # limit and check each candidate task's evidence paths against what these branches already change.
-    busy_projects, troubled_projects = {}, {}
-    released_pauses = []
-    for room in (rooms.get("rows") or []):
-        status = str(room.get("status") or "")
-        project, cid8 = str(room.get("project") or ""), str(room.get("cid") or "")[:8]
-        # a-stale-pause-releases-its-project: a paused room whose work moved to an heir, or that has been
-        # silent for PAUSED_HOLD_H, is nobody's work in progress - it must not hold the project for days
-        # (dd27b3bd held vicus from 2026-09-24; ea78bf37 held pie-js after handing over to 61d5eee1).
-        if status == "paused" and project and paused_is_stale(room):
-            released_pauses.append("%s on %s" % (cid8, project))
-            continue
-        if status in BUSY_STATES and project:
-            busy_projects.setdefault(project, []).append(
-                {"cid": cid8, "branch": str(room.get("branch") or ""),
-                 "workdir": str(room.get("workdir") or ""), "task": str(room.get("task") or "")})
-        elif status in TROUBLED_STATES and project:
-            troubled_projects.setdefault(project, cid8)
+    busy_projects, troubled_projects, released_pauses, released_errors = project_locks(rooms.get("rows") or [])
 
+    if released_errors:
+        say("errored rooms not holding their project (nothing can resume them, or %.0f h passed; each is a card on the panel): %s"
+            % (_stale.ERROR_HOLD_H, ", ".join(released_errors)))
     if released_pauses:
         say("paused rooms not holding their project (handed over, or silent > %.0f h): %s"
             % (PAUSED_HOLD_H, ", ".join(released_pauses)))
@@ -2298,12 +2317,12 @@ def run(force_dry):
         active, max_active, (" (%s)" % ", ".join(lane_named)) if lane_named else ""))
     locked_summary = ["%s on %s" % (",".join(entry["cid"] for entry in rlist), project)
                       for project, rlist in sorted(busy_projects.items())]
-    locked_summary += ["%s on %s" % (cid8, project) for project, cid8 in troubled_projects.items()
+    locked_summary += ["%s on %s" % (hold["cid"], project) for project, hold in troubled_projects.items()
                        if project not in busy_projects]
     say("projects locked or limited: %s" % (", ".join(locked_summary) or "none"))
     if troubled_projects:
-        say("rooms left in error: %s" % ", ".join("%s on %s" % (c, p)
-                                                  for p, c in troubled_projects.items()))
+        say("rooms left in error: %s" % ", ".join("%s on %s" % (hold["cid"], project)
+                                                  for project, hold in troubled_projects.items()))
     for cid, project, why in stale:
         say("stale: %s on %s - %s" % (cid[:8], project, why))
         tell("rig-autodispatch/1: room %s on %s looks stale - %s. Not stopped or deleted; this is a "
diff --git a/devtools-stacks/review-panel/cards.js b/devtools-stacks/review-panel/cards.js
index 7a5b465..4206ab0 100644
--- a/devtools-stacks/review-panel/cards.js
+++ b/devtools-stacks/review-panel/cards.js
@@ -33,11 +33,11 @@ addDict({
     r_split: "План не розбив задачу надійно: потрібне розбиття людиною.",
     r_contradiction: "Scout знайшов суперечність, яку не розв'язати самому. Подробиці нижче.",
     r_verdict: "Усі пункти ({boxes}) позначено: прийняти чи повернути?", r_decision: "Задача чекає твого рішення. Подробиці нижче.",
-    r_audit_hold: "Другий порожній прогін: кімната не змінила файл задачі. Потрібна людина.",
+    r_audit_hold: "Кімната працювала над задачею і не змінила її файл. Rig спробує знову сам через {after_h} год після позначки (кожен наступний порожній прогін удвічі довший, до {cap_h} год) або одразу, коли файл задачі змінять; можна й скинути позначку тут.",
     r_empty_rooms: "Збій rig: за добу на цю задачу відкрито кімнат {opened}, порожніх з них {rooms}. Кімната не змогла передати задачу новій, і rig не відкриватиме нових, поки не зміниться причина.",
     r_out_of_steps: "Кімната вичерпала кроки.", r_gave_up: "Кімнату покинуто після повторів.",
     r_review_exhausted: "Рев'ю просило правки {rounds} разів, а далі rig не йде.",
-    r_room_error: "Кімната завершилась помилкою, і rig її не повторює.", r_room_stuck: "Кімната застрягла.",
+    r_room_error: "Кімната завершилась помилкою, і rig її не повторює. Продовжити, почати з чистої бази чи закрити - твоє рішення.", r_room_stuck: "Кімната застрягла.",
     tr_merged: "Задачу злито.", tr_paused: "Задача на паузі.", tr_fix_round: "Кімната працює над правками рев'ю, раунд {rounds}.", tr_room: "Кімната працює над задачею.",
     tr_review_running: "Іде рев'ю.", tr_depends_on: "Чекає на {on}.", tr_blocked_on: "Чекає: файл задачі каже, що вона заблокована.",
     tr_umbrella: "Парасолька: сама не запускається, зіллється, коли злиті всі етапи. Відкритих етапів: {n}.",
@@ -85,11 +85,11 @@ addDict({
     r_split: "The plan could not split the task reliably: a person has to split it.",
     r_contradiction: "The scout found a contradiction it cannot settle. Details below.",
     r_verdict: "All boxes ({boxes}) are ticked: accept or send back?", r_decision: "The task waits for your decision. Details below.",
-    r_audit_hold: "A second empty run: the room left the task file unchanged. A person is needed.",
+    r_audit_hold: "A room worked the task and left its file unchanged. The rig tries again by itself {after_h} h after the mark (each further empty run waits twice as long, up to {cap_h} h) or as soon as the task file is edited; you can also clear the mark here.",
     r_empty_rooms: "Rig fault: {opened} rooms were opened on this task today, {rooms} of them empty. A room could not hand the task to a new one, and the rig opens no more until the reason changes.",
     r_out_of_steps: "The room ran out of steps.", r_gave_up: "The room was given up after retries.",
     r_review_exhausted: "Review asked for changes {rounds} times and the rig goes no further.",
-    r_room_error: "The room ended in an error and the rig does not retry it.", r_room_stuck: "The room is stuck.",
+    r_room_error: "The room ended in an error and the rig does not retry it. Continue, restart from a clean base or close - your call.", r_room_stuck: "The room is stuck.",
     tr_merged: "The task is merged.", tr_paused: "The task is paused.", tr_fix_round: "The room is working on the review's changes, round {rounds}.", tr_room: "A room is working on the task.",
     tr_review_running: "Review is running.", tr_depends_on: "Waits for {on}.", tr_blocked_on: "Waits: the task file says it is blocked.",
     tr_umbrella: "Umbrella: it is never run itself and merges when every stage is merged. Open stages: {n}.",
diff --git a/devtools-stacks/review-panel/pages/now.html b/devtools-stacks/review-panel/pages/now.html
index 8a00151..48d17a6 100644
--- a/devtools-stacks/review-panel/pages/now.html
+++ b/devtools-stacks/review-panel/pages/now.html
@@ -296,7 +296,7 @@ function drawQueue(d){
   // The reason is one Ukrainian line (rigcore.panel.holds); the dispatcher's own sentence is folded under it. No line: the sentence.
   const reasonOf = g => lang === "uk" && g.line ? esc(g.line) + "<details class=says><summary>" + esc(t("q_raw")) + "</summary><div class=why>" + foreign(g.raw) + "</div></details>" : foreign(g.raw);
   const held = (q.held || []).map(g => "<div class=prow><span class=k>×" + g.count + "</span><span>" + esc(g.project) + ": " +
-    reasonOf(g) + (g.category === "audit" ? " → <a href='/inbox'>" + esc(t("q_audit")) + "</a>" : "") + "</span></div>").join("");
+    reasonOf(g) + (g.unblock && lang === "uk" ? " <b>→ " + esc(g.unblock) + "</b>" : "") + (g.category === "audit" ? " → <a href='/inbox'>" + esc(t("q_audit")) + "</a>" : "") + "</span></div>").join("");
   if(q.counted === false){
     const open = q.open || {}, total = Object.keys(open).reduce((n, k) => n + open[k], 0);
     $("queue").innerHTML = "<h2>" + esc(t("q_title")) + " <small>" + esc(t("q_openSub", {n: total})) + "</small></h2>" +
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
        drift.append("%s is missing: the rigcore half goes first (devtools-stacks/rig-core/install --ref <sha>); this rig-autodispatch "
                     "imports it at the top and would fail every tick" % (root + RIGCORE_MODULE))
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
