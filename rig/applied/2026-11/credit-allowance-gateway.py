#!/usr/bin/env python3
"""A per-call credit allowance is read, costed by class, spent evenly and comes back at the refill (LXC 104, gateway).

rig-model-2026-10-06-a-per-call-credit-allowance-is-spent-evenly-and-comes-back-at-the-refill. The provider's own balance is read by
`quota-watch` (registry `adapter.quota.balance` + `credits`) into a `credits` window of quota-state.json; the quota gate holds a provider
whose balance is under the cheapest call until the refill (or until the first reading that affords a call), the planner sizes a model's
capacity by its cost class, and the panel's provider card shows the unit, today's use and the refill. No notices.

Installs six files (a file at neither its 'from' md5 (live = origin/main at BASE) nor its 'to' md5 stops the install, nothing written):

  /etc/litellm/quota_state.py            the credits helpers (cost class, cheapest call, refill clock, the first reading above it)
  /etc/litellm/quota_gate.py             a balance refusal holds until the refill clock, not RECHECK_HOURS; freed by a reading that affords a call
  /etc/litellm/providers-registry.json   the modelscope entry: balance endpoint, credits (cost by class, refill clock) and its description line
  /usr/local/bin/quota-watch             reads the balance, derives the day's budget and pace, falls back to the spend-log estimate
  /usr/local/bin/model-plan              a model's capacity = the day's budget over its cost class
  /usr/local/bin/provider-state          carries the day's use and budget of a credits window to the panel row

The panel files (devtools-stacks/rig-core/rigcore/panel/provider_state.py, providers.py, devtools-stacks/review-panel/pages/providers.html)
are deployed with the panel, not by this script.

Dry run by default (prints the plan, writes nothing). `--apply` writes under /run/model-plan.lock, every Python source is compiled first,
the FIRST backup of each file is kept as `<file>.bak-credit-allowance`, a second run says "already installed". `--rollback --apply` restores.
Nothing is restarted: quota_state/quota_gate are loaded by the proxy at its next `litellm-reload` (the steps are printed).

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

SLUG = "credit-allowance"
L = "devtools-stacks/litellm/"
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("CREDIT_ALLOWANCE_LOCK_WAIT", "1700"))      # a model-plan run takes up to 1500 s
# (repo file, live path, 'from' md5 = the live file on 104 on 2026-10-06, 'to' md5 = the repo's file after this change, mode)
ORDER = [
    (L + "quota_state.py", "/etc/litellm/quota_state.py", "7a0d945c67ab8c66829f0b8c21626365", "5457cd6ac1ca34ed6bd7e266f99b234a", 0o644),
    (L + "quota_gate.py", "/etc/litellm/quota_gate.py", "87ec846f2d64a64a6737fa35782bb319", "644fd851b4ebf6af1432b1082e791f5e", 0o644),
    (L + "providers-registry.json", "/etc/litellm/providers-registry.json", "528d117538733adccd8a034f6241fc2e", "625ef0c227e939dc503ac7c8f1229b7f", 0o644),
    (L + "quota-watch", "/usr/local/bin/quota-watch", "f5e6980d8962be208eba4e263868d5ba", "168fed403b571ba8cd2b848816e2e8db", 0o755),
    (L + "model-plan", "/usr/local/bin/model-plan", "4348583b69edeaa34a2f4fc130da139e", "ab03d860dd4345fce93710acd329b9c1", 0o755),
    (L + "provider-state", "/usr/local/bin/provider-state", "a7be9d6fe00d410141b77f54c22f709b", "7840e3f878c297411c529da393136387", 0o755),
]
STEPS = """
Installed. As root on the gateway:
  1. quota-watch && quota-watch --print          want: a `credits` row for the modelscope basket with the measured balance (0 / 0 while it is spent)
  2. litellm-reload --why "credit allowance: balance refusal holds until the refill"      # quota_state.py / quota_gate.py are loaded by the proxy
  3. model-plan --apply --write                  (or wait for the timer) - the capacity of a credit provider's models follows their cost class
  4. journalctl -u litellm --since "-3min" --no-pager | grep -E "quota_gate|Traceback|ERROR" | tail      # no traceback
Rollback:  python3 this.py --rollback --apply   then litellm-reload.
"""


def md5(path):
    with open(path, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def say(text):
    print(text)


def source_path(source, repo):
    return os.path.join(source, repo)


def plan(source, root):
    """`[(repo, src, live, state, mode, to)]` with state `new` | `current` | `stale`; raises SystemExit on a file nobody planned for."""
    rows, bad = [], []
    for repo, live, old, new, mode in ORDER:
        src, target = source_path(source, repo), root + live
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
        elif have == old:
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
    for _repo, live, _old, _new, _mode in ORDER:
        backup = root + live + ".bak-" + SLUG
        if not os.path.isfile(backup):
            say("  no backup for %s" % live)
            continue
        say("  %s %s from %s" % ("restore" if apply else "would restore", live, os.path.basename(backup)))
        if apply:
            shutil.copy2(backup, root + live + ".tmp-" + SLUG)
            os.replace(root + live + ".tmp-" + SLUG, root + live)
        done += 1
    if not apply:
        say("dry run: --apply restores %d file(s)" % done)
    else:
        say("Rolled back. Next, as root on the gateway:  litellm-reload --why \"rollback credit allowance\"")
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
