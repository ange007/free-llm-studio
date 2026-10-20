#!/usr/bin/env python3
"""A `model-plan --apply --write` and the `model-plan --apply` preview straight after it plan the same lanes (LXC 104).

Measured 2026-10-04 23:05: a write, then a preview on the same inputs, differed in 31 lane groups (code-fb4 ling-3.0-flash-sante:free ->
apodex-1.1-mini:free, bulk-fb2 codestral-2508 -> deepseek-v4-flash-0731, ...); the next timer write would have flipped them and restarted the
gateway for nothing. A write verifies (it probes the shortlist, orders by the probed latency, and drops a link whose provider is spent -
`model-probe` does not ask a spent provider and stores nothing for it); a preview made no probe and read none of that. A run that does not
verify now reads the verdicts probe.json holds (under a day old, as `probe_cached` does) and asks the same spent-provider question, so the two
plan alike. Read-only proof on 104: against a copy of the live config the old file proposed 542 diff lines, this one 0.

Patches only /usr/local/bin/model-plan, as a unified diff against origin/main at BASE applied by exact context. The file is touched only when
its live md5 is exactly the 'from' md5 (the live file, equal to origin/main at BASE); the 'to' md5 means "already installed"; anything else is
drift and NOTHING is written. The patched text must come out with the 'to' md5 (the repo's file) before it is written. A first backup
`.bak-write-preview-parity` is kept beside the file; --rollback restores it. Writes only with --apply, and then holds the planner's lock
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

SLUG = "write-preview-parity"
BASE = "9337815"
# repo path -> (live path, md5 'from' = the live file now, md5 'to' = the repo's file after this change)
FILES = {
    'devtools-stacks/litellm/model-plan': ('/usr/local/bin/model-plan', 'ec2f33b3c7440f4d9e58bc23d910fb28', '3be426123d6e1b4dfbd9388eddf5634a'),
}
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("WRITE_PREVIEW_LOCK_WAIT", "1700"))   # a model-plan run takes up to 1500 s

STEPS = """
Installed (under /run/model-plan.lock). Nothing to restart. As root on the gateway:
  1. model-plan --apply                                  # preview, writes config.yaml.proposed only
       want: "Difference: 0 lines" (or only the changes the inputs really call for) - before this, 31 lane groups on the live config.
  2. model-plan --apply --write                          # only when the preview is right; ends with a gateway reload
  3. model-plan --apply                                  # straight after the write: want "Difference: 0 lines"
Rollback:  python3 this.py --rollback --apply     (then model-plan --apply --write to plan again with the old file)
"""
ROLLBACK_STEPS = """
Rolled back. Nothing to restart; the next model-plan run uses the old file.
"""

DIFF = r'''diff --git a/devtools-stacks/litellm/model-plan b/devtools-stacks/litellm/model-plan
index b768ae0..b68ada7 100644
--- a/devtools-stacks/litellm/model-plan
+++ b/devtools-stacks/litellm/model-plan
@@ -2085,6 +2085,38 @@ def _probe_fresh(row):
         return False
 
 
+class StoredProbes:
+    """A prober that asks nobody: `probe_cached` answers from the verdicts `probe.json` already holds, on the rule the real one
+    uses (a verdict under `max_age` seconds old is enough). Measured 2026-10-04 23:05: a `--write` (which verifies: it probes the
+    shortlist, drops a link that does not answer and orders by the probed latency) and a preview straight after it (no prober, so none
+    of that) disagreed in 31 lane groups on the same inputs, because the preview ignored the very verdicts the write had just stored.
+    With this a preview reads them, so a write followed by a preview plans the same lanes. A route with no fresh verdict is
+    `unprobed`: it stands as it is, nothing asked - what a preview always did with it.
+
+    One thing a verifying run decides without a verdict to store: a provider whose allowance is spent is not asked (`model-probe`'s
+    `_spent_note`, read from quota_gate) and the link is dropped as "no answer", nothing written to probe.json - so a preview can only
+    know it by asking the same question. Measured the same night: the write dropped `apodex-1.1-mini:free` (openrouter-free, spent)
+    and `codestral-2508` (mistral, spent) and left no row behind. `prober` is the loaded `model-probe` module, or None."""
+    max_age = 86400
+
+    def __init__(self, prober=None):
+        self.prober = prober
+
+    def probe_cached(self, provider, model, timeout=30, force=False, store=None):
+        import time as _time
+        row = (load_json_cached(PROBE_STORE_FILE) or {}).get("%s|%s" % (provider, model))
+        if isinstance(row, dict) and _time.time() - float(row.get("ts") or 0) < self.max_age:
+            return dict(row, cached=True)
+        note = ""
+        try:
+            note = self.prober._spent_note(provider, model) if self.prober is not None else ""
+        except Exception:                                            # noqa: BLE001 - no answer is "ask", which a preview does not
+            note = ""
+        if note:
+            return {"ok": False, "skipped": True, "latency": 0, "error": note}
+        return {"ok": True, "unprobed": True}
+
+
 def probe_verdict(item):
     """("", "") when nothing is known or the failure was transient; otherwise (code, why).
 
@@ -3278,6 +3310,9 @@ def chain_for(name, tier, models, pol, depth=None, prober=None, store=None, time
         alive = []
         for m in pool:
             r = prober.probe_cached(m["provider"], m["id"], timeout=timeout, force=force, store=store)
+            if r.get("unprobed"):
+                alive.append(m)                  # nothing is known and nothing was asked: it stands as it is
+                continue
             if not r.get("ok") and not r.get("slow"):
                 why = r.get("error") or "did not answer"
                 if probe_failure_kind(why) == "busy":
@@ -4965,6 +5000,8 @@ def plan_lane(name, tier, models, pol, prober=None, store=None, timeout=30, forc
     """
     usage_now = usage_now if usage_now is not None else {}
     heads_taken = heads_taken if heads_taken is not None else set()
+    if prober is None:
+        prober = StoredProbes()          # a run that makes no call still reads the verdicts a verifying run stored
     picked = chain_for(name, tier, models, pol, prober=prober, store=store, timeout=timeout, force=force)
     full = list(picked)                    # agent-lanes-survive-one-provider: before any position is cut
     if scorer is not None:
@@ -5014,11 +5051,6 @@ def plan_lane(name, tier, models, pol, prober=None, store=None, timeout=30, forc
     # while a candidate exists. Probed like every other link when a prober is given (a refused one stays out).
     if name in AGENT_LANES and picked:
         def _answers(m):
-            if prober is None:
-                # the stored verdict a live run would act on: a preview must not admit what a write drops
-                stored = stored_probe(m)
-                return not (isinstance(stored, dict) and stored.get("ok") is False and _probe_fresh(stored)
-                            and probe_failure_kind(stored.get("error") or "") != "busy")
             r = prober.probe_cached(m["provider"], m["id"], timeout=timeout, force=force, store=store)
             return bool(r.get("ok") or r.get("slow") or probe_failure_kind(r.get("error") or "") == "busy")
         picked, relaxed, dropped = widen_lane(name, tier, models, pol, picked, verify=_answers)
@@ -5314,6 +5346,8 @@ def main():
             store = prober.load(prober.OUT, {})
             print("Verification is on: every choice gets a real call (%d s, cached for a day)"
                   % args.probe_timeout)
+    else:
+        prober = StoredProbes(load_prober())      # no call is made; the stored verdicts and the spent-provider rule are read as a write reads them
 
     scorer = None
     if args.score:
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
