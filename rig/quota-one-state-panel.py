#!/usr/bin/env python3
"""quota-one-state, panel half: the truthful /providers page and the Now page's limits (LXC 109, devtools).

rig-model-2026-10-04-provider-map-s04 (one quota source): the /providers page edits the ONE lane-membership setting and shows the
one quota state the gateway's `quota-watch` writes (carried to the panel's mirror by litellm-usage-push). Installs four files:

  /usr/local/bin/review-server                         (the carried registry path, the new endpoints)
  /usr/local/share/review-panel/panel.js
  /usr/local/share/review-panel/pages/providers.html
  /usr/local/share/review-panel/pages/now.html

NOT installed here: the `rigcore` package (rigcore/panel/providers.py, provider_state.py, now.py). It goes through
`devtools-stacks/rig-core/install --ref <sha>`, which restarts review-server. ORDER: rig-core install first, then this script,
then `systemctl restart review-server` (review-server reads the carried registry path at start, so it must restart anyway).

A file that is at neither its 'from' nor its 'to' md5 stops the install with nothing written. Nothing is restarted here. Writes only
with `--apply`. Idempotent: a second run prints "already installed" and writes nothing; a run that stopped half way resumes. The
FIRST backup of each file is kept as `<file>.bak-quota-one-state-panel`; review-server is compiled as Python before anything is
written (panel.js and the pages are copied as they are: no JavaScript engine is assumed on the host).

Usage:  python3 quota-one-state-panel.py [--source-dir DIR | --source-tar PATH|-] [--root DIR] [--ref SHA] [--apply]
        python3 quota-one-state-panel.py --rollback [--root DIR] [--apply]
  --source-dir  a tree holding devtools-stacks/host-scripts/ and devtools-stacks/review-panel/ at the commit to install (default:
                the checkout this script is in)
  --source-tar  the same as a tar, e.g.
                git archive <ref> devtools-stacks/host-scripts devtools-stacks/review-panel | ssh ... python3 - --source-tar -
  --root        prefix for every live path (a test's scratch tree)
  --ref         the commit sha to print in the rig-core install command of the steps (default: the string <sha>)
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

SLUG = "quota-one-state-panel"
BASE = "8c6e6db"
D = "devtools-stacks/"

# (repo file, live path, accepted 'from' md5s or None when the file is new, mode of a new file)
ORDER = [
    (D + "host-scripts/review-server", "/usr/local/bin/review-server", ("d4e4733b4743591b18e0b5b3bf6a1eee",), 0o755),
    (D + "review-panel/panel.js", "/usr/local/share/review-panel/panel.js", ("786fe32632389a807979a69541f98849",), 0o644),
    (D + "review-panel/pages/providers.html", "/usr/local/share/review-panel/pages/providers.html",
     ("abca3fe36363e9fdd2ce98b4ca3a8389",), 0o644),
    (D + "review-panel/pages/now.html", "/usr/local/share/review-panel/pages/now.html", ("859409f3162ea655eb16f2e9a0aef624",), 0o644),
]

STEPS = """
Installed. Nothing is restarted yet. The ORDER is: (1) rig-core install, (2) this script, (3) restart review-server.
  1. (if not done yet) the rigcore package, from the commit that holds rigcore/panel/providers.py, provider_state.py and now.py;
     it restarts review-server itself:
       git archive --format=tar %(ref)s devtools-stacks/rig-core devtools-stacks/studio-bridge/bridge.py devtools-stacks/studio-bridge/goal-watch.py \\
         | ssh <109> python3 /path/to/devtools-stacks/rig-core/install --ref %(ref)s --source-tar -
     (read the docstring of devtools-stacks/rig-core/install: --dry-run first, --no-restart skips the restarts)
  2. this script (done)
  3. systemctl restart review-server       # needed in any case: it reads the carried registry path (the mirror's
                                           # providers-registry.json, pushed by litellm-usage-push) only at start
  4. curl -s -o /dev/null -w "%%{http_code}\\n" http://127.0.0.1:<panel port>/providers          # 200; open /providers and /now
     journalctl -u review-server --since "-2min" --no-pager | grep -E "Traceback|ERROR" | tail    # nothing
  5. md5sum parity with `git show %(ref)s:<repo path>`; a second `python3 quota-one-state-panel.py --apply` prints "already installed".
The hypervisor script (quota-one-state-hypervisor.py) must already be applied, or the mirror has no carried registry yet.
Rollback:  python3 quota-one-state-panel.py --rollback --apply   then systemctl restart review-server
"""
ROLLBACK_STEPS = "\nRolled back: the four files are the ones that were live before. Next:  systemctl restart review-server\n"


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
    ap.add_argument("--ref", default="<sha>", help="commit sha shown in the rig-core install command of the steps")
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
    print(STEPS % {"ref": args.ref})
    return 0


if __name__ == "__main__":
    sys.exit(main())
