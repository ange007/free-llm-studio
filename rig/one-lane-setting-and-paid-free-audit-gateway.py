#!/usr/bin/env python3
"""Four paid / free fixes from the 2026-10-05 audit, and the lane setting per price class, as code (LXC 104, gateway).

  A. a provider whose allowance is spent until a known reset never heads a lane: the live `plan` was headed by a subscription spent to 10-11
  B. an unpriced model of a METERED account is paid, whatever the owner's list of free providers holds (registry-derived, no names)
  C. a subscription's models are PREPAID (`included`), not free: gated by the subscription's switch, planned as before while it is on
  D. rig-model-2026-10-05-one-lane-setting-per-price-class: `lanes:` in providers.yaml (free / paid x all | strong_last | last | off), read by
     ONE module (`lane_policy.py`); a policy without `lanes:` plans exactly as before. The policy itself is NOT changed by this script: the
     migration is `rig/migrate-policy-to-lanes-gateway.py`, run when the panel reads `lanes:`.

Installs fourteen files (the first one is new):

  /etc/litellm/lane_policy.py       the one reader / text writer of `lanes:`, the recommendation and its owner-set rule
  /etc/litellm/last_chance.py       the queue splits a provider by the price class of the row (`lane_policy.queued`)
  /usr/local/bin/model-plan         A (head_blocked, chain_penalty), B (free_account), C (`included`, `_prepaid`), D (`lanes:`)
  /usr/local/bin/model-catalog      C: a flat plan's rows are `included`, free only on the provider's stated zero
  /usr/local/bin/provider-discover, provider-audit, provider-state, policy-drift, model-daily-cap, model-usage-json, model-widen,
  /usr/local/bin/last-chance-scrub   read the policy through `lane_policy.normalise` (the old `paid:` / `lead:` / `last_chance:` views)
  /usr/local/bin/quota-watch        the spend guard switches a `lanes:` priced class off (and records it as the owner's)
  /usr/local/bin/provider-apply     `lanes` requests, the recommendation on activation, a removed provider's entry

A file that is at neither its 'from' md5 (the live file, equal to origin/main at BASE) nor its 'to' md5 (the repo's file after this change)
stops the install with nothing written. The source files must have the 'to' md5, or nothing is written either; every Python source is compiled
before anything is written. Writes only with `--apply`, and then holds the planner's lock (/run/model-plan.lock) for the whole run, so no
model-plan run is replaced under itself. Idempotent: a second run prints "already installed" and writes nothing; a run that stopped half way
resumes. The FIRST backup of each file is kept as `<file>.bak-lane-setting-gateway`; --rollback restores them and removes the new file.
Nothing is restarted here: the commands are read at their next run; `last_chance.py` is loaded by the proxy's gate, so it takes effect at the
next `litellm-reload` (the steps say so).

Usage:  python3 this.py [--source-dir DIR | --source-tar PATH|-] [--root DIR] [--apply]
        python3 this.py --rollback [--root DIR] [--apply]
  --source-dir  a tree holding devtools-stacks/litellm/ at the commit to install (default: the checkout this script is in)
  --source-tar  the same as a tar, e.g.   git archive <ref> devtools-stacks/litellm | ssh ... pct exec 104 -- python3 /tmp/this.py --source-tar -
  --root        prefix for every live path (a test's scratch tree)
"""
import argparse
import fcntl
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
import time

SLUG = "lane-setting-gateway"
BASE = "9c65aaa"
L = "devtools-stacks/litellm/"
HEX = re.compile(r"^[0-9a-f]{32}$")
PLAN_LOCK = "/run/model-plan.lock"
LOCK_WAIT = float(os.environ.get("LANE_SETTING_LOCK_WAIT", "1700"))      # a model-plan run takes up to 1500 s
ABSENT = "-"                                                               # the 'from' of a file this install creates

# (repo file, live path, 'from' md5 = the live file (measured on 104, equal to origin/main at BASE), 'to' md5 = the repo's file after this change)
ORDER = [
    # the library first, the files that import it after: a timer firing between two writes finds the new command's library there
    (L + "lane_policy.py", "/etc/litellm/lane_policy.py", ABSENT, "cf963c26ba01cc844d1c8c88fcaf85d5"),
    (L + "last_chance.py", "/etc/litellm/last_chance.py", "e45c7c68fc8d125e5e4d12706143c27a", "a49a0e4e200c31c95eedff6278a99e80"),
    (L + "model-catalog", "/usr/local/bin/model-catalog", "7f660a4f8e14edf6aca13d2573de3fc5", "c343b3983555aae34f64bc5dc17513d7"),
    (L + "model-plan", "/usr/local/bin/model-plan", "852daf6e6607755f1a1a4369d487d099", "24e6590361e0faa296281be150901a3a"),
    (L + "provider-discover", "/usr/local/bin/provider-discover", "8f3cceddfabae9098b55f56f7cff99fb", "2a78b0758f91b202a8907b7f401ef669"),
    (L + "provider-audit", "/usr/local/bin/provider-audit", "bcbb6983e7a84cf2d9889107b06699a9", "174ebc0f879c38dcf30d3ab25c0f86e0"),
    (L + "provider-state", "/usr/local/bin/provider-state", "76af9b842adc788609af7ba911024529", "0d2429a585b7d16b3fd213cabb3e1505"),
    (L + "policy-drift", "/usr/local/bin/policy-drift", "a4b4cb03fa35ceaa5a8df0b705402d5b", "8051f4366f521beb74c08c67199f7b45"),
    (L + "model-daily-cap", "/usr/local/bin/model-daily-cap", "d59e2b8614db2e95602eea4394255512", "83a06aaca6dd4a98eee4f3098f541301"),
    (L + "model-usage-json", "/usr/local/bin/model-usage-json", "86a85219f16b8a7ef44746b4d2204739", "620a70d3b45b5ca0a777583bec6f6fcb"),
    (L + "model-widen", "/usr/local/bin/model-widen", "ac6da245cc3568deebb67eba3ccfa354", "adafd067631a9f396d625ec05fa537bc"),
    (L + "last-chance-scrub", "/usr/local/bin/last-chance-scrub", "2804825ed96c665c1c52a0e258c2a26d", "185ed62920b70a5731710ded42d837a2"),
    (L + "quota-watch", "/usr/local/bin/quota-watch", "600a1b0bbe0edd7714114192da1c1454", "f70e56a2c1fdc467c11438a320c14026"),
    (L + "provider-apply", "/usr/local/bin/provider-apply", "debb3865beba7ea7224eccb1e2ea6f70", "2c4df2d61c1d07368f4faed9c893637b"),
]

STEPS = """
Installed (under /run/model-plan.lock). Nothing was restarted. As root on the gateway:
  1. litellm-reload                                     # last_chance.py is imported by the proxy's gate: it now imports lane_policy.py
  2. model-catalog && provider-discover --all --merge   # a flat plan's rows become `included` (free only on a stated zero). BOTH commands:
                                                        #   the discovered baskets come back with the second
  3. model-plan --check                                 # read-only. Expected on the live data (measured 2026-10-06 against a copy):
                                                        #   `plan` and `plan-paid` are headed by a modelscope model, not by the spent
                                                        #   subscription (it stays a fallback); two unpriced opencode-zen models
                                                        #   (`test`, `jev-1.13`) are left out; every other lane line is unchanged
  4. model-plan --apply                                 # preview: "Difference: ..." lines only for what step 3 listed
     model-plan --apply --write                         # only when the preview is right
     model-plan --apply                                 # straight after the write: "Difference: 0 lines"
     (if it is not 0 the first time, write once more and preview again: two runs until 0, never a third guess)
  5. The lane setting itself waits for the panel: when `rigcore.panel.providers` reads `lanes:`, run
       python3 rig/migrate-policy-to-lanes-gateway.py            (dry run: prints the lanes block and the legacy views)
       python3 rig/migrate-policy-to-lanes-gateway.py --apply
     then step 3 once more: the same lanes, line for line.
  6. md5sum parity with `git show <ref>:<repo path>`; a second `python3 this.py --apply` prints "already installed".
Rollback:  python3 this.py --rollback --apply     (then litellm-reload, and model-catalog && provider-discover --all --merge, then
              model-plan --apply --write to plan again with the old files; the migration, if it was run, has its own --rollback FIRST:
              the old files do not read `lanes:`)
"""
ROLLBACK_STEPS = ("\nRolled back: the files are the ones that were live before (lane_policy.py is removed). Next:  litellm-reload\n"
                  "(if the policy was migrated, roll that back first: python3 rig/migrate-policy-to-lanes-gateway.py --rollback --apply)\n")


def md5_bytes(data):
    return hashlib.md5(data).hexdigest()


def md5_of(path):
    with io.open(path, "rb") as handle:
        return md5_bytes(handle.read())


def check_source(repo, data):
    """Refuse a source that does not parse: nothing is written from a broken file."""
    first = data.split(b"\n", 1)[0]
    if repo.endswith(".json"):
        json.loads(data.decode("utf-8"))
    elif repo.endswith(".py") or (first.startswith(b"#!") and b"python" in first):
        compile(data.decode("utf-8"), repo, "exec")


def write(real, data, new_file):
    """Write `data` at `real` in one step, after keeping the FIRST backup of what was there (a new file leaves a marker instead)."""
    backup = real + ".bak-" + SLUG
    if new_file:
        io.open(real + ".new-" + SLUG, "w").close()
        mode = 0o644
    else:
        if not os.path.exists(backup):
            shutil.copy2(real, backup)
        mode = os.stat(real).st_mode & 0o7777
    tmp = real + ".tmp-" + SLUG
    with io.open(tmp, "wb") as handle:
        handle.write(data)
    os.chmod(tmp, mode)
    os.replace(tmp, real)


def source_tree(args):
    if args.source_tar:
        scratch = tempfile.mkdtemp(prefix="lane-setting-src-")
        raw = sys.stdin.buffer if args.source_tar == "-" else io.open(args.source_tar, "rb")
        with tarfile.open(fileobj=raw, mode="r|*") as archive:
            try:
                archive.extractall(scratch, filter="data")           # Python 3.12+: no absolute paths, no links out
            except TypeError:
                archive.extractall(scratch)
        return scratch
    return args.source_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def hold_the_plan_lock(root):
    """The planner's own lock, held until this process ends: a model-plan run in progress must not have its file replaced under it.
    Exits with nothing written after LOCK_WAIT."""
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
    for _repo, live, old, _new in reversed(ORDER):
        real = root + live
        backup = real + ".bak-" + SLUG
        marker = real + ".new-" + SLUG
        if old == ABSENT:
            what = "remove the file this install created" if os.path.exists(marker) else "was not created by this install: nothing to undo"
        else:
            what = "restore the backup" if os.path.exists(backup) else "no backup: nothing to undo"
        print("%s: %s" % (real, what if apply else "would " + what))
        if not apply:
            continue
        if old == ABSENT and os.path.exists(marker):
            os.remove(real)
            os.remove(marker)
        elif old != ABSENT and os.path.exists(backup):
            shutil.copy2(backup, real)
    print(ROLLBACK_STEPS if apply else "\n(nothing was changed: add --apply)")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--source-dir", default="")
    ap.add_argument("--source-tar", default="")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="undo this install (with --apply)")
    args = ap.parse_args(argv)
    root = args.root.rstrip("/")
    lock = hold_the_plan_lock(root) if args.apply else None       # noqa: F841 - held until this process ends
    if args.rollback:
        return rollback(root, args.apply)
    unfilled = [repo for repo, _live, old, new in ORDER if not ((old == ABSENT or HEX.match(old)) and HEX.match(new))]
    if unfilled:
        sys.exit("the 'from' / 'to' md5 constants of this script are not filled in yet for: %s" % ", ".join(unfilled))
    source = source_tree(args)
    plan, refused = [], []
    for repo, live, old, new in ORDER:
        real = root + live
        src_path = os.path.join(source, *repo.split("/"))
        if not os.path.exists(src_path):
            sys.exit("%s is not in the source tree %s" % (repo, source))
        data = io.open(src_path, "rb").read()
        check_source(repo, data)
        want = md5_bytes(data)
        if want != new:
            sys.exit("%s in the source tree has md5 %s, not the %s this script installs - wrong --source-dir / --ref? nothing written"
                     % (repo, want, new))
        if not os.path.exists(real):
            if old != ABSENT:
                sys.exit("%s does not exist - this is not the host this change was written for" % real)
            print("%s: absent -> %s  to install (a new file)" % (real, want))
            plan.append((real, data, "todo", True))
            continue
        have = md5_of(real)
        if have == want:
            state = "done"
        elif old != ABSENT and have == old:
            state = "todo"
        else:
            state = "drifted"
            refused.append("%s (md5 %s: neither %s nor %s)" % (real, have, old[:8], want[:8]))
        print("%s: md5 %s -> %s  %s" % (real, have, want, {"done": "already installed", "todo": "to install", "drifted": "DRIFTED"}[state]))
        plan.append((real, data, state, False))
    if refused:
        sys.exit("refusing to install, nothing written - the live file is not what this change was written against "
                 "(origin/main at %s):\n  %s" % (BASE, "\n  ".join(refused)))
    if all(state == "done" for _p, _d, state, _n in plan):
        print("\nalready installed")
        return 0
    if not args.apply:
        print("\n(nothing was written: add --apply)")
        return 0
    for real, data, state, new_file in plan:
        if state == "done":
            continue
        write(real, data, new_file)
        print("%s: written (%s)" % (real, "a new file" if new_file else "first backup %s.bak-%s" % (real, SLUG)))
    print(STEPS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
