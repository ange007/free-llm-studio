#!/usr/bin/env python3
"""litellm-usage-push carries the one learned-limits file to the panel host (hypervisor). The gateway's quota_gate writes
/etc/litellm/model-limits.json (what each model's own 429s named; a per-day 0 is "not on this plan"); this transport copies it every 15 minutes,
with the credits files it already carries, to the mirror directory on 109 where the `/providers` card reads it. A file the gateway has not
written yet is not an error. Install the gateway script FIRST.

Patches only the files listed in FILES, each as a unified diff against origin/main at BASE applied by exact context. A file is touched
only when its live md5 is exactly the 'from' md5 (the live file, equal to origin/main at BASE - measured on the hypervisor (serv1) on 2026-10-04); the
'to' md5 means "already installed"; anything else is drift and NOTHING is written. The patched text must come out with the 'to' md5 (the
repo's file) before it is written. A first backup `.bak-learn-limits-hypervisor` is kept beside each file; --rollback restores them.
Writes only with --apply. Nothing is restarted here: the steps are printed at the end.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply]
"""
import argparse
import ast
import hashlib
import io
import json
import os
import shutil
import sys
import time

SLUG = "learn-limits-hypervisor"
BASE = "002f1f1"
# repo path -> (live path, md5 'from' = the live file now, None for a NEW file, md5 'to' = the repo's file after this change, python?)
FILES = {
    'devtools-stacks/host-scripts/litellm-usage-push': ('/usr/local/bin/litellm-usage-push', '91cb042ddae5ec7c6a7a8b0c5d07c8cc', '6cce0ea4e1fc7dc72a91bdb6a722688c', False),
}
# live path -> {md5 of a live file that is a known EARLIER state: the message that says what to install first}
PREREQ = {}
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("LEARN_LIMITS_LOCK_WAIT", "1700"))   # a model-plan run takes up to 1500 s
USE_LOCK = False
# The Copilot-only verdict store this change generalises: carried into the one store, then moved aside (None: this host has none).
MIGRATION = None

STEPS = """
Installed. The timer picks it up on its next run (every 15 minutes); to see it now, on the hypervisor:
  1. systemctl start litellm-usage-push ; journalctl -u litellm-usage-push --since "-2min" --no-pager | grep -E "model-limits|!!"
       want: "model-limits.json refreshed (N bytes)", or "(model-limits.json not on 104 yet)" before the first 429 that names a limit.
  2. pct exec 109 -- ls -l /mnt/mega/free-llm-studio/devtools-stacks/litellm/model-limits.json
Rollback:  python3 this.py --rollback --apply
"""
ROLLBACK_STEPS = """
Rolled back. The next timer run no longer carries model-limits.json.
"""

DIFF = r'''diff --git a/devtools-stacks/host-scripts/litellm-usage-push b/devtools-stacks/host-scripts/litellm-usage-push
index fe79067..95a0b94 100644
--- a/devtools-stacks/host-scripts/litellm-usage-push
+++ b/devtools-stacks/host-scripts/litellm-usage-push
@@ -124,10 +124,11 @@ done
 
 # What the panel's Now page (`/api/now`, rigcore.panel.now) reads about quotas and failures, carried the same
 # way and to the same directory: the free band and credit, Cloudflare's allowance, the providers waiting for a
-# quota to return, and the gateway's own `systemctl --failed` (one unit name a line; absent means "not read",
+# quota to return, the limits each model's own 429 named (model-limits.json, quota_gate's one file: the `/providers`
+# card shows them), and the gateway's own `systemctl --failed` (one unit name a line; absent means "not read",
 # an empty file means "nothing failed"). A file the gateway has not written yet is not an error here.
 MIRROR_DIR=$(dirname "$DEST")
-for f in openrouter-credits.json cloudflare-credits.json quota-replan.json; do
+for f in openrouter-credits.json cloudflare-credits.json quota-replan.json model-limits.json; do
   T=$(mktemp)
   if pct pull "$SRC_CT" "/etc/litellm/$f" "$T" >/dev/null 2>&1; then
     if pct push "$DST_CT" "$T" "$MIRROR_DIR/$f" >/dev/null 2>&1; then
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
    """The planner's own lock, held until this process ends: quota_gate is loaded by the proxy and a model-plan run ends with a gateway
    reload, so a reload between two writes of this script would start a half-installed gateway. Exits with nothing written after LOCK_WAIT."""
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


# ---- the Copilot verdict store, carried into the one plan-availability store ----------------------------------------------------

def migration_paths(root):
    old, new = MIGRATION
    return root + old, root + new


def migrated_store(old_text):
    """The one store's content for an old Copilot verdict file ({sku, period, probes, models: {name: {usable, at}}}): the plan under the
    keyless name `-`, each verdict a row with the time it was given. The old file was Copilot's alone, so the provider is named here."""
    old = json.loads(old_text)
    models = {}
    for name, verdict in sorted((old.get("models") or {}).items()):
        models["-|" + name] = {"key": "-", "model": name, "provider": "github_copilot",
                               "usable": bool(verdict.get("usable")), "at": float(verdict.get("at") or 0)}
    return {"version": 1, "migrated_from": os.path.basename(MIGRATION[0]),
            "plans": {"-": {"plan": old.get("sku"), "period": old.get("period"), "probes": int(old.get("probes") or 0)}}, "models": models}


def migration_state(root):
    """`pending` (the old file is still there to carry), `done` (the one store exists) or `none`."""
    if not MIGRATION:
        return "none"
    old, new = migration_paths(root)
    if os.path.exists(old):
        return "pending"
    return "done" if os.path.exists(new) else "none"


def migrate(root):
    """Carry the old file's verdicts into the one store (merged into it when the proxy has already started one), then move the old
    file aside. Returns the number of verdicts carried."""
    old, new = migration_paths(root)
    store = migrated_store(read(old))
    if os.path.exists(new):
        kept = json.loads(read(new))
        kept.setdefault("plans", {}).setdefault("-", store["plans"]["-"])
        for key, row in store["models"].items():
            kept.setdefault("models", {}).setdefault(key, row)
        kept["migrated_from"] = store["migrated_from"]
        store = kept
    os.makedirs(os.path.dirname(new), exist_ok=True)
    tmp = new + ".tmp-" + SLUG
    io.open(tmp, "w", encoding="utf-8").write(json.dumps(store, indent=1, sort_keys=True))
    os.replace(tmp, new)
    for path in (old, os.path.splitext(old)[0] + ".why.txt"):       # the Copilot-only store is gone: its file and its note are kept aside
        if os.path.exists(path):
            backup = path + ".bak-" + SLUG
            if not os.path.exists(backup):
                os.replace(path, backup)
    return len(store["models"])


def unmigrate(root, apply):
    old, new = migration_paths(root)
    data = json.loads(read(new)) if os.path.exists(new) else {}
    ours = data.get("migrated_from") == os.path.basename(old) and all(r.get("key") == "-" for r in data.get("models", {}).values())
    kept = [p for p in (old, os.path.splitext(old)[0] + ".why.txt") if os.path.exists(p + ".bak-" + SLUG)]
    what = ("restore the Copilot verdict file%s%s" % ("s" if len(kept) > 1 else "", ", remove the store this script made" if ours else
                                                      ", keep the store (it holds limits learned since)")) if kept else "no migration to undo"
    print("%s: %s" % (new, what if apply else "would " + what))
    if apply and kept:
        for path in kept:
            os.replace(path + ".bak-" + SLUG, path)
        if ours:
            os.remove(new)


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
    if MIGRATION:
        unmigrate(root, apply)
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
    pending = migration_state(root) == "pending"
    if not plan and not pending:
        print("already installed: every file has the repo's md5, nothing to do")
        return 0
    for real, new in plan:
        if not args.apply:
            print("%s: would be %s" % (real, "added" if not os.path.exists(real) else "patched"))
        else:
            existed = os.path.exists(real)
            write(real, new)
            print("%s: %s" % (real, ("patched (first backup %s.bak-%s)" % (real, SLUG)) if existed else "added"))
    if pending:
        old, new = migration_paths(root)
        if args.apply:
            print("%s: %d verdict(s) carried into %s; the old file is kept as %s.bak-%s" % (old, migrate(root), new, old, SLUG))
        else:
            print("%s: would be carried into %s (the old file kept aside)" % (old, new))
    print(STEPS if args.apply else "\n(nothing was written: add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
