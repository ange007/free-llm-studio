#!/usr/bin/env python3
"""quota-one-state, hypervisor half: the registry carry that no longer reverts the gateway's edits (Proxmox host).

rig-host-2026-10-05-the-registry-carry-reverts-every-edit-made-on-the-gateway: `provider-request-carry` copied the checkout's
providers-registry.json over the gateway's every 2 minutes, so an edit made on the gateway (or an install of the gateway half
of this change) was undone. The new carry takes the gateway's installed registry as the one copy and `litellm-usage-push` carries
it on to the panel's mirror. Installs two files:

  /usr/local/bin/provider-request-carry   (from either md5: origin/main at BASE, or the live file, which differs from it)
  /usr/local/bin/litellm-usage-push

APPLY THIS SCRIPT BEFORE quota-one-state-gateway.py: with the old carry still running, the gateway's new registry is reverted
within 2 minutes. A file that is at neither its 'from' nor its 'to' md5 stops the install with nothing written. Nothing is
restarted (both are timer-driven). Writes only with `--apply`. Idempotent: a second run prints "already installed" and writes
nothing; a run that stopped half way resumes. The FIRST backup of each file is kept as `<file>.bak-quota-one-state-hv`; Python,
JSON and bash are checked before anything is written.

Usage:  python3 quota-one-state-hypervisor.py [--source-dir DIR | --source-tar PATH|-] [--root DIR] [--apply]
        python3 quota-one-state-hypervisor.py --rollback [--root DIR] [--apply]
  --source-dir  a tree holding devtools-stacks/host-scripts/ at the commit to install (default: the checkout this script is in)
  --source-tar  the same as a tar, e.g.  git archive <ref> devtools-stacks/host-scripts | ssh ... python3 - --source-tar -
  --root        prefix for every live path (a test's scratch tree)
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

SLUG = "quota-one-state-hv"
BASE = "8c6e6db"
H = "devtools-stacks/host-scripts/"

# (repo file, live path, accepted 'from' md5s or None when the file is new, mode of a new file)
ORDER = [
    (H + "litellm-usage-push", "/usr/local/bin/litellm-usage-push", ("6cce0ea4e1fc7dc72a91bdb6a722688c",), 0o755),
    (H + "provider-request-carry", "/usr/local/bin/provider-request-carry",
     ("cae4b7281441ec91582ece92905226ce", "9fedd72e86ca89523d3a78cac9817538"), 0o755),
]

STEPS = """
Installed. Nothing to restart: both scripts run from their timers.
  APPLY THIS SCRIPT BEFORE the gateway one (quota-one-state-gateway.py): the old carry would revert the gateway registry.
  The next provider-request-carry run (within 2 minutes) reads the gateway's /etc/litellm/providers-registry.json, and the next
  litellm-usage-push pushes that registry to the panel's mirror (the panel's review-server reads it from there - it must be
  restarted after the panel half is installed).
  Check:  journalctl -t provider-request-carry --since "-5min" --no-pager | tail ; md5sum parity with `git show <ref>:<repo path>`.
  A second `python3 quota-one-state-hypervisor.py --apply` prints "already installed".
Rollback:  python3 quota-one-state-hypervisor.py --rollback --apply
"""
ROLLBACK_STEPS = "\nRolled back: both scripts are the ones that were live before. Nothing to restart.\n"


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
    elif first.startswith(b"#!") and (b"bash" in first or first.rstrip().endswith(b"/sh")):
        scratch = tempfile.mkdtemp(prefix="quota-one-state-sh-")
        try:
            path = os.path.join(scratch, "script")
            with io.open(path, "wb") as handle:
                handle.write(data)
            done = subprocess.run(["bash", "-n", path], capture_output=True, text=True)
            if done.returncode != 0:
                raise ValueError("%s: bash -n: %s" % (repo, done.stderr.strip()))
        finally:
            shutil.rmtree(scratch, ignore_errors=True)


def write(real, data, mode):
    """Write `data` at `real` in one step, after keeping the FIRST backup of what was there."""
    os.makedirs(os.path.dirname(real), exist_ok=True)
    if os.path.exists(real):
        backup = real + ".bak-" + SLUG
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
        scratch = tempfile.mkdtemp(prefix="quota-one-state-src-")
        raw = sys.stdin.buffer if args.source_tar == "-" else io.open(args.source_tar, "rb")
        with tarfile.open(fileobj=raw, mode="r|*") as archive:
            try:
                archive.extractall(scratch, filter="data")           # Python 3.12+: no absolute paths, no links out
            except TypeError:
                archive.extractall(scratch)
        return scratch
    return args.source_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def rollback(root, apply):
    for _repo, live, accepted, _mode in reversed(ORDER):
        real = root + live
        backup = real + ".bak-" + SLUG
        if os.path.exists(backup):
            what = "restore the backup"
        elif accepted is None:
            what = "remove the new file"
        else:
            what = "no backup: nothing to undo"
        print("%s: %s" % (real, what if apply else "would " + what))
        if apply:
            if os.path.exists(backup):
                shutil.copy2(backup, real)
            elif accepted is None and os.path.exists(real):
                os.remove(real)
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
    if args.rollback:
        return rollback(root, args.apply)
    source = source_tree(args)
    plan, refused = [], []
    for repo, live, accepted, mode in ORDER:
        real = root + live
        src_path = os.path.join(source, *repo.split("/"))
        if not os.path.exists(src_path):
            sys.exit("%s is not in the source tree %s" % (repo, source))
        data = io.open(src_path, "rb").read()
        check_source(repo, data)
        want = md5_bytes(data)
        if not os.path.exists(real):
            if accepted is not None:
                sys.exit("%s does not exist - this is not the host this change was written for" % real)
            have = None
        else:
            have = md5_of(real)
        if have == want:
            state = "done"
        elif have is None or accepted is None or have in accepted:
            state = "todo"
        else:
            state = "drifted"
            refused.append("%s (md5 %s: neither %s nor the one to install)" % (real, have, "/".join(a[:8] for a in (accepted or ()))))
        print("%s: md5 %s -> %s  %s" % (real, have or "(new)", want, {"done": "already installed", "todo": "to install",
                                                                      "drifted": "DRIFTED"}[state]))
        plan.append((real, data, state, mode))
    if refused:
        sys.exit("refusing to install, nothing written - the live file is not what this change was written against "
                 "(origin/main at %s):\n  %s" % (BASE, "\n  ".join(refused)))
    if all(state == "done" for _p, _d, state, _m in plan):
        print("\nalready installed")
        return 0
    if not args.apply:
        print("\n(nothing was written: add --apply)")
        return 0
    for real, data, state, mode in plan:
        if state == "done":
            continue
        write(real, data, mode)
        print("%s: written (first backup %s.bak-%s)" % (real, real, SLUG))
    print(STEPS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
