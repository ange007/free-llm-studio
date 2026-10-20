#!/usr/bin/env python3
"""The planner and quota items of 2026-10-06 (second pass): a head leaves for a reason, slow is not refusal, a 402 that asks for a payment
method is the owner's step, and a lane for small calls (LXC 104).

  1. `model-plan`: a live lane head is replaced only by a challenger that is better by a margin, when the head failed (spent, unusable,
     resting, a failure share over the limit), or after the same challenger has beaten it N planning passes in a row (`head_hold:` in
     providers.yaml, defaults 5 points / 40% / 6 passes; state `head-hold.json` beside plan-membership.json, written by a --write only).
  2. `model-refusals`: a timeout, 408 or 504 is `slow`, not a refusal: it is never a deny; the routes that mostly came back late go to
     `slow-routes.json`, which `model-plan` reads as a slow tail.
  3. `quota_gate` / `provider-state` / `quota-replan` / `model-plan` / registry: a 402 is classified by its words (spent: comes back by a
     clock; needs_owner: a payment method, card, invoice or billing page). A needs-owner provider is held, asked once an hour, never
     `permanent`, told to the owner once with the billing URL; `providers-state.json` rows carry `error_kind`, `billing_url`,
     `owner_reason`, `answers`; the membership file gets the code `needs_owner`. Registry `access` gains `free_tier_card` /
     `free_tier_topup` with `free_tier: {models, limits}` (SambaNova, OpenRouter); `free_tier.py` reads it: a card-gated model is free,
     within its limits, once a call shows the account answers.
  4. `model-plan`: the default lane `condense` (RIG_CONDENSER_LANE) for small calls, planned from data when the policy has no `condense`.

Installs seven files (a file at neither its 'from' md5 (live = origin/main at BASE) nor its 'to' md5 stops the install, nothing written):

  /etc/litellm/free_tier.py              new
  /etc/litellm/quota_gate.py             classify_402, the needs-owner hold   (the proxy reads it at its next reload)
  /etc/litellm/providers-registry.json   sambanova: free_tier_card; openrouter: free_tier_topup
  /usr/local/bin/model-plan              head hold, slow routes, free tier, condense lane, needs_owner
  /usr/local/bin/model-refusals          the slow class
  /usr/local/bin/quota-replan            the owner's step is not a ban
  /usr/local/bin/provider-state          the words of a 402, `answers`

providers.yaml is the owner's and is NOT written here. Dry run by default (prints the plan, writes nothing). `--apply` writes under
/run/model-plan.lock, every Python source is compiled first, the FIRST backup of each file is kept as `<file>.bak-<SLUG>`, a second run
says "already installed". `--rollback --apply` restores the backups and removes the new file. Nothing is restarted.

Usage:  python3 this.py [--source-dir DIR] [--root DIR]            dry run
        python3 this.py [--source-dir DIR] [--root DIR] --apply
        python3 this.py --rollback [--root DIR] [--apply]
"""
import argparse
import ast
import fcntl
import hashlib
import os
import shutil
import sys
import time

SLUG = "gateway-planner-2026-10-06b"
BASE = "1041893"
L = "devtools-stacks/litellm/"
ABSENT = "absent"
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("GATEWAY_PLANNER_LOCK_WAIT", "1700"))      # a model-plan run takes up to 1500 s
# (repo file, live path, 'from' md5 = the live file on 104 on 2026-10-06 (= origin/main at BASE), 'to' md5 = the repo's file, mode)
ORDER = [
    (L + "free_tier.py", "/etc/litellm/free_tier.py", ABSENT, "81586678bdece3e9b323a44c36cac2a7", 0o644),
    (L + "quota_gate.py", "/etc/litellm/quota_gate.py", "70a27d4214c5a4e0d2e444cbc95e6eca", "2e25d3f4d9d91fcd05f09af8aad782ec", 0o644),
    (L + "providers-registry.json", "/etc/litellm/providers-registry.json", "318ed396705e13b732f1a4d20a7d2217", "4e2ab2b892b77475379a82295ff4e98d", 0o644),
    (L + "model-plan", "/usr/local/bin/model-plan", "f73e8dd0a587ab2dc67087613117afda", "24e6590361e0faa296281be150901a3a", 0o755),
    (L + "model-refusals", "/usr/local/bin/model-refusals", "8f26d590340b4a6744e35a8eee5b1212", "6caaff4bc289e1b36c3028a943e082f4", 0o755),
    (L + "quota-replan", "/usr/local/bin/quota-replan", "ebfb3835387c4551f3503c5803fd923a", "dcf6a468e5f74ec08fda411884c44ae7", 0o755),
    (L + "provider-state", "/usr/local/bin/provider-state", "b2ec5a7181d05961686f35254e0771e2", "0d2429a585b7d16b3fd213cabb3e1505", 0o755),
]
STEPS = """
Installed. As root on the gateway:
  1. model-plan --check                    want: a `condense` lane planned from the default, every other lane's head unchanged
  2. provider-state                        (the timer does it) want: sambanova `error_kind: needs_owner` and a `billing_url`
  3. model-refusals --dry-run              want: `came back late` lines for routes that timed out, no new deny for them
  4. the proxy reads quota_gate.py at its next reload: litellm-reload (or the next planner write)
  5. model-plan --apply --write            (or wait for the timer)
Rollback:  python3 this.py --rollback --apply   then  model-plan --apply --write.
"""


def md5(path):
    with open(path, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def say(text):
    print(text)


def plan(source, root):
    """`[(repo, src, live, state, mode, to)]` with state `new` | `current`; raises SystemExit on a file nobody planned for."""
    rows, bad = [], []
    for repo, live, old, new, mode in ORDER:
        src, target = os.path.join(source, repo), root + live
        if not os.path.isfile(src):
            bad.append("%s: the source file is missing" % repo)
            continue
        if new.startswith("TO_"):
            bad.append("%s: the script still holds the placeholder 'to' md5" % repo)
            continue
        if md5(src) != new:
            bad.append("%s: the source is not the 'to' md5 %s" % (repo, new))
            continue
        have = md5(target) if os.path.isfile(target) else None
        if have == new:
            state = "current"
        elif have == old or (have is None and old == ABSENT):
            state = "new"
        else:
            bad.append("%s: the live file is at neither 'from' %s nor 'to' %s (it is %s)" % (live, old, new, have))
            continue
        rows.append((repo, src, target, state, mode, new))
    if bad:
        for line in bad:
            say("  STOP " + line)
        raise SystemExit(2)
    for repo, src, _t, _s, _m, _n in rows:
        if not repo.endswith(".json"):
            with open(src, encoding="utf-8") as handle:
                ast.parse(handle.read(), repo)                  # compile everything before anything is written
    return rows


def lock(root, wait):
    path = root + PLAN_LOCK
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle = open(path, "w")
    end = time.time() + wait
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except OSError:
            if time.time() > end:
                raise SystemExit("the planner holds %s; nothing written" % PLAN_LOCK)
            time.sleep(5)


def write(src, target, mode):
    backup = target + ".bak-" + SLUG
    if os.path.isfile(target) and not os.path.exists(backup):
        shutil.copy2(target, backup)                              # the FIRST backup is kept
    temporary = target + ".tmp-" + SLUG
    shutil.copyfile(src, temporary)
    os.chmod(temporary, mode)
    os.replace(temporary, target)


def install(source, root, apply):
    rows = plan(source, root)
    todo = [row for row in rows if row[3] == "new"]
    for repo, _s, target, state, _m, to in rows:
        say("  %-8s %s (to %s)" % (state, target, to[:8]))
    if not todo:
        say("already installed")
        return 0
    if not apply:
        say("dry run: %d file(s) would be written; --apply writes them" % len(todo))
        return 0
    handle = lock(root, LOCK_WAIT)
    try:
        for _repo, src, target, _state, mode, _to in todo:
            write(src, target, mode)
            say("  written %s" % target)
    finally:
        handle.close()
    say(STEPS)
    return 0


def rollback(root, apply):
    done = 0
    for _repo, live, old, _new, _mode in ORDER:
        backup = root + live + ".bak-" + SLUG
        target = root + live
        if old == ABSENT:                                         # a file this install added: removed, nothing to restore
            if os.path.isfile(target):
                say("  %s %s" % ("remove" if apply else "would remove", live))
                if apply:
                    os.remove(target)
                done += 1
            continue
        if not os.path.isfile(backup):
            say("  no backup for %s" % live)
            continue
        say("  %s %s from %s" % ("restore" if apply else "would restore", live, os.path.basename(backup)))
        if apply:
            shutil.copy2(backup, target + ".tmp-" + SLUG)
            os.replace(target + ".tmp-" + SLUG, target)
        done += 1
    if not apply:
        say("dry run: --apply restores %d file(s)" % done)
    else:
        say("Rolled back. Then:  model-plan --apply --write   (head-hold.json and slow-routes.json are inert without the new planner; delete them if you like)")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--rollback", action="store_true")
    parser.add_argument("--root", default="")
    parser.add_argument("--source-dir", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    args = parser.parse_args(argv)
    if args.rollback:
        return rollback(args.root, args.apply)
    return install(args.source_dir, args.root, args.apply)


if __name__ == "__main__":
    sys.exit(main())
