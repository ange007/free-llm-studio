#!/usr/bin/env python3
"""Widening adds a link only on evidence that it works, and one plan is the same plan twice (LXC 104, `model-plan`).

Measured 2026-10-04 22:07-22:10: `model-plan --apply --write` placed `deep-research-max-preview` (its probe: 429 quota) as the fb2 of
reasoning, code, review and plan; a preview a minute later proposed `antigravity-preview` (its probe: 400 "only supports Interactions API")
for all four. `widen_lane` now adds a link only with a successful call in the spend log within 7 days (the deployment's own), a passed fresh
probe, or a learned limit row with `usable: true`; an unusable or unproven one is never added and the lane stays narrower, saying why. A
preview reads the same stored probe verdicts a verifying write acts on, and tied candidates are ordered by provider and id, not by input order.

Patches only /usr/local/bin/model-plan, as a unified diff against origin/main at BASE applied by exact context. The file is touched only when
its live md5 is exactly the 'from' md5 (the live file, equal to origin/main at BASE); the 'to' md5 means "already installed"; anything else is
drift and NOTHING is written. The patched text must come out with the 'to' md5 (the repo's file) before it is written. A first backup
`.bak-widen-evidence` is kept beside the file; --rollback restores it. Writes only with --apply, and then holds the planner's lock
(/run/model-plan.lock) for the whole run, so no model-plan run is replaced under itself. Nothing is restarted: model-plan is a command, the
next run uses the new file.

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

SLUG = "widen-evidence"
BASE = "1cc9c0e"
# repo path -> (live path, md5 'from' = the live file now, md5 'to' = the repo's file after this change)
FILES = {
    'devtools-stacks/litellm/model-plan': ('/usr/local/bin/model-plan', '6caed83bb09d84c1a578f7ad40d09ae9', 'ec2f33b3c7440f4d9e58bc23d910fb28'),
}
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("WIDEN_EVIDENCE_LOCK_WAIT", "1700"))   # a model-plan run takes up to 1500 s

STEPS = """
Installed (under /run/model-plan.lock). Nothing to restart. As root on the gateway:
  1. model-plan --check | grep -E "stays narrower|widened|only .* link"      # read-only; no deep-research or antigravity link unless evidenced
  2. model-plan --apply                                                        # preview, writes config.yaml.proposed only
       want: the four room lanes list no link that has no successful call in 7 days, no passed probe and no learned usable limit.
  3. model-plan --apply --write                                                # only when the preview is right; ends with a gateway reload
  4. run step 2 again: the same proposal (the diff against the new live config is empty).
Rollback:  python3 this.py --rollback --apply     (then model-plan --apply --write to plan again with the old file)
"""
ROLLBACK_STEPS = """
Rolled back. Nothing to restart; the next model-plan run uses the old file.
"""

DIFF = r'''diff --git a/devtools-stacks/litellm/model-plan b/devtools-stacks/litellm/model-plan
index 494414d..b768ae0 100644
--- a/devtools-stacks/litellm/model-plan
+++ b/devtools-stacks/litellm/model-plan
@@ -2066,6 +2066,25 @@ PERMANENT_PROBE = (("402", "payment required: the account needs money"),
                    ("410", "the provider has removed this model"))
 
 
+def stored_probe(item):
+    """The row `model-probe` keeps for this route (`basket|model`, our provider names), or None."""
+    store = load_json_cached(PROBE_STORE_FILE) or {}
+    model = str(item.get("id") or "")
+    for basket in provider_map.names_of(str(item.get("provider") or "")):
+        for candidate in ("%s|%s" % (basket, model), "%s|%s" % (basket, model.split("/")[-1])):
+            if candidate in store:
+                return store[candidate]
+    return None
+
+
+def _probe_fresh(row):
+    import time as _time
+    try:
+        return (_time.time() - float(row.get("ts"))) / 3600.0 <= PROBE_TRUST_HOURS
+    except (TypeError, ValueError):
+        return False
+
+
 def probe_verdict(item):
     """("", "") when nothing is known or the failure was transient; otherwise (code, why).
 
@@ -2073,17 +2092,7 @@ def probe_verdict(item):
     while fresh: a 402 from three days ago may have been paid since.
     """
     import time as _time
-    store = load_json_cached(PROBE_STORE_FILE) or {}
-    provider = str(item.get("provider") or "")
-    model = str(item.get("id") or "")
-    row = None
-    for basket in provider_map.names_of(provider):
-        for candidate in ("%s|%s" % (basket, model), "%s|%s" % (basket, model.split("/")[-1])):
-            if candidate in store:
-                row = store[candidate]
-                break
-        if row is not None:
-            break
+    row = stored_probe(item)
     if not isinstance(row, dict) or row.get("ok") is not False:
         return "", ""
     stamp = row.get("ts")
@@ -4740,6 +4749,52 @@ WIDEN_FLOOR_STEPS = (10, 20)
 WIDEN_NOTES = {}              # lane -> {"relaxed": [...], "short": bool, "dropped": [(id, provider, reason)]}
 
 
+# Widening adds a link only on positive evidence that it works on THIS account. A listed model is not evidence:
+# measured 2026-10-04, `deep-research-max-preview` (its probe answered 429 "quota exceeded") and `antigravity-preview`
+# (its probe answered 400 "only supports Interactions API") were each placed as the fb2 of four lanes. Three sources
+# count, and they are files, so a preview and a write read the same ones:
+#   * a successful call in the spend log within WIDEN_EVIDENCE_DAYS (`reliability.json`'s per-deployment days; the
+#     provider's own rate does not count - its other models' calls say nothing about this one);
+#   * a passed probe (`probe.json`, `ok: true`, inside PROBE_TRUST_HOURS);
+#   * a learned limit row (plan_limits.py) with `usable: true`.
+WIDEN_EVIDENCE_DAYS = 7
+NO_EVIDENCE = ("no evidence it works on this plan (no successful call in %d days, no passed probe, no learned usable limit)"
+               % WIDEN_EVIDENCE_DAYS)
+
+
+def _spend_log_successes(item):
+    """Successful calls the spend log counted for this deployment (its own days, not its provider's) in the window."""
+    import datetime as _dt
+    provider = item.get("provider")
+    model = str(item.get("id") or "")
+    days = _reliability_days((_reliability_daily().get("deployments") or {}),
+                             ("%s/%s" % (prefix_word(provider), model), "%s/%s" % (provider, model)))
+    today = _dt.datetime.now(_dt.timezone.utc).date()
+    total = 0
+    for day, (_calls, ok) in days.items():
+        try:
+            age = (today - _dt.date(*[int(p) for p in str(day).split("-")[:3]])).days
+        except (TypeError, ValueError):
+            continue
+        if 0 <= age <= WIDEN_EVIDENCE_DAYS:
+            total += int(ok)
+    return total
+
+
+def link_evidence(item):
+    """Why this route is believed to work on this account: a sentence, or "" when nothing shows that it does."""
+    learned = learned_row(item.get("provider"), item.get("id"))
+    if learned and learned.get("usable") is True:
+        return "a learned limit row says it is usable"
+    ok = _spend_log_successes(item)
+    if ok > 0:
+        return "%d successful call(s) in the spend log in %d days" % (ok, WIDEN_EVIDENCE_DAYS)
+    row = stored_probe(item)
+    if isinstance(row, dict) and row.get("ok") is True and _probe_fresh(row):
+        return "a passed probe"
+    return ""
+
+
 def _widen_ok(rows):
     return len(rows) >= WIDEN_LINKS and len({r.get("provider") for r in rows}) >= WIDEN_PROVIDERS
 
@@ -4763,6 +4818,11 @@ def widen_blocker(m, tier, pol, name):
         return "its tool call was measured failing"
     if big_unusable(m):
         return "it does not answer at 30k, or answers wrongly"
+    learned = learned_row(m.get("provider"), m.get("id"))
+    if learned and learned.get("usable") is False:
+        return "not on this plan (a learned limit of 0, or a call the plan refused)"
+    if not link_evidence(m):
+        return NO_EVIDENCE
     return ""
 
 
@@ -4814,7 +4874,8 @@ def widen_lane(name, tier, models, pol, picked, verify=None):
         # rated before unrated, a measured tool call before an unmeasured one, then the better rating, then
         # the larger allowance
         cands.sort(key=lambda mh: (mh[1] is None, big_for(mh[0]).get("tools_ok") is not True,
-                                   -(mh[1] or 0), -(mh[0].get("capacity") or 0)))
+                                   -(mh[1] or 0), -(mh[0].get("capacity") or 0),
+                                   str(mh[0].get("provider")), str(mh[0].get("id"))))   # a total order: no tie is left to input order
         added = []
         safe = [c for c in cands if c[0].get("provider") not in unsafe]
         while safe and not _widen_ok(rows()):
@@ -4863,6 +4924,11 @@ def widen_report(name, picked, relaxed, dropped):
     if not _widen_ok(picked):
         print("   %s: [!!] only %d link(s) on %d provider(s) after every relaxation"
               % (name, len(picked), providers))
+    if not _widen_ok(picked):
+        blind = [i for i, _p, w in dropped if w == NO_EVIDENCE]
+        if blind:
+            print("   %s: stays narrower - %d candidate(s) have no evidence that they work on this plan, so none was added"
+                  % (name, len(blind)))
     if relaxed or not _widen_ok(picked):
         by_reason = {}
         for i, p, w in dropped:
@@ -4949,7 +5015,10 @@ def plan_lane(name, tier, models, pol, prober=None, store=None, timeout=30, forc
     if name in AGENT_LANES and picked:
         def _answers(m):
             if prober is None:
-                return True
+                # the stored verdict a live run would act on: a preview must not admit what a write drops
+                stored = stored_probe(m)
+                return not (isinstance(stored, dict) and stored.get("ok") is False and _probe_fresh(stored)
+                            and probe_failure_kind(stored.get("error") or "") != "busy")
             r = prober.probe_cached(m["provider"], m["id"], timeout=timeout, force=force, store=store)
             return bool(r.get("ok") or r.get("slow") or probe_failure_kind(r.get("error") or "") == "busy")
         picked, relaxed, dropped = widen_lane(name, tier, models, pol, picked, verify=_answers)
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
    """Write `text` at `real` in one step, after keeping the FIRST backup of what was there."""
    tmp = real + ".tmp-" + SLUG
    io.open(tmp, "w", encoding="utf-8", newline="").write(text)
    backup = real + ".bak-" + SLUG
    if not os.path.exists(backup):
        shutil.copy2(real, backup)
    shutil.copymode(real, tmp)
    os.replace(tmp, real)


def hold_the_plan_lock(root):
    """The planner's own lock, held until this process ends: a model-plan run in progress must not have its file replaced under it.
    Exits with nothing written after LOCK_WAIT."""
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
    for _repo, (live, _before, _after) in sorted(FILES.items()):
        real = root + live
        backup = real + ".bak-" + SLUG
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
    lock = hold_the_plan_lock(root) if args.apply else None       # noqa: F841 - held until this process ends
    if args.rollback:
        return rollback(root, args.apply)
    hunks = split_diff(DIFF)
    plan, drift = [], []
    for repo, (live, before, after) in sorted(FILES.items()):
        real = root + live
        if not os.path.exists(real):
            drift.append("%s does not exist - this is not the host this change was written for" % real)
            continue
        text = read(real)
        have = md5_text(text)
        if have == after:
            print("%s: already installed (md5 %s)" % (real, have))
        elif have != before:
            drift.append("%s: md5 %s is neither origin/main at %s (%s) nor the installed file (%s)" % (real, have, BASE, before, after))
        else:
            new = patch_text(text, hunks[repo], real)
            if md5_text(new) != after:
                drift.append("%s: the patch gives md5 %s, not the repo's %s" % (real, md5_text(new), after))
            else:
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
            print("%s: would be patched" % real)
        else:
            write(real, new)
            print("%s: patched (first backup %s.bak-%s)" % (real, real, SLUG))
    print(STEPS if args.apply else "\n(nothing was written: add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
