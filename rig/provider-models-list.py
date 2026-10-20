#!/usr/bin/env python3
"""The models fold of every /providers card (LXC 109, devtools): the page and the route that feeds it.

rig-panel-2026-10-05-each-provider-card-lists-its-models: each card gets a fold «моделі (N)», collapsed by default. Opening it asks
`GET /api/dash/provider-models?provider=<id>` (rigcore.panel.models: one join of the catalogue, the learned limits, the plan's lanes, the
written config and the health snapshot); the card payload only carries the count. Installs three files:

  /usr/local/bin/review-server                              (the route; `dash_provider_models` comes from rigcore)
  /usr/local/share/review-panel/pages/providers.html        (the fold, its filters, its lazily drawn rows and the free / priced lines)
  /usr/local/lib/free-llm/provider_map.py                    (the registry reader rig-autodispatch imports: OpenCode Zen and Go share a host)

NOT installed here: the `rigcore` package (rigcore/panel/models.py, providers.py, provider_state.py). It goes through
`devtools-stacks/rig-core/install --ref <sha>`, which restarts review-server. ORDER: rig-core install first (a review-server without the new
rigcore answers the route with an error and the cards show no fold), then this script, then `systemctl restart review-server`.

A file that is at neither its 'from' md5 (the live file, equal to origin/main at BASE) nor its 'to' md5 (the repo's file after this change)
stops the install with nothing written. The source files must have the 'to' md5, or nothing is written either. Nothing is restarted here.
Writes only with `--apply`. Idempotent: a second run prints "already installed" and writes nothing; a run that stopped half way resumes.
The FIRST backup of each file is kept as `<file>.bak-provider-models-list`; review-server is compiled as Python before anything is written
(the page is copied as it is: no JavaScript engine is assumed on the host).

Usage:  python3 provider-models-list.py [--source-dir DIR | --source-tar PATH|-] [--root DIR] [--ref SHA] [--apply]
        python3 provider-models-list.py --rollback [--root DIR] [--apply]
  --source-dir  a tree holding devtools-stacks/host-scripts/, devtools-stacks/review-panel/ and devtools-stacks/litellm/provider_map.py at the commit to install (default: the
                checkout this script is in)
  --source-tar  the same as a tar, e.g.
                git archive <ref> devtools-stacks/host-scripts devtools-stacks/review-panel devtools-stacks/litellm/provider_map.py | ssh ... python3 - --source-tar -
  --root        prefix for every live path (a test's scratch tree)
  --ref         the commit sha to print in the rig-core install command of the steps (default: the string <sha>)
"""
import argparse
import hashlib
import io
import os
import re
import shutil
import sys
import tarfile
import tempfile

SLUG = "provider-models-list"
BASE = "b711ddb"
D = "devtools-stacks/"
HEX = re.compile(r"^[0-9a-f]{32}$")

# (repo file, live path, 'from' md5 = the live file now (origin/main at BASE), 'to' md5 = the repo's file after this change, mode)
ORDER = [
    (D + "host-scripts/review-server", "/usr/local/bin/review-server", "bf2d89064fc2470c08050be431c1fee0", "11e4b6bf23d249e6b228309c4f2ef5da", 0o755),
    (D + "review-panel/pages/providers.html", "/usr/local/share/review-panel/pages/providers.html", "68488a3dbc6f89451e5ccc7c4012ce64",
     "d42ff20f2c3d8eb2c1119612415fbb3f", 0o644),
    # the dispatch host's copy of the registry reader (rig-autodispatch imports it): two plans of one vendor share a host, and the old copy
    # answers None for the host alone; this one names the plan that owns the generic prefix, and a request URL names its own plan
    (D + "litellm/provider_map.py", "/usr/local/lib/free-llm/provider_map.py", "5edd4ca5ae54728c492cda3a921ee44a", "6dec58487a40a0bf340436a7cca7e2cb", 0o644),
]

STEPS = """
Installed. Nothing is restarted yet. The ORDER is: (1) rig-core install, (2) this script, (3) restart review-server.
  1. (if not done yet) the rigcore package, from the commit that holds rigcore/panel/models.py (without --no-restart it also restarts review-server and oh-telegram):
       git archive --format=tar %(ref)s devtools-stacks/rig-core devtools-stacks/oh-telegram/bridge.py devtools-stacks/oh-telegram/goal-watch.py \\
         | ssh <109> python3 /path/to/devtools-stacks/rig-core/install --ref %(ref)s --source-tar - --no-restart
     (--no-restart: the bridge did not change, so oh-telegram must not be restarted; review-server is restarted in step 3. --dry-run first)
  2. this script (done)
  3. systemctl restart review-server
  4. curl -s -o /dev/null -w "%%{http_code}\\n" http://127.0.0.1:<panel port>/providers                 # 200
     curl -s "http://127.0.0.1:<panel port>/api/dash/provider-models?provider=<a registry id>" | head -c 300   # {"ok": true, "count": ...
     journalctl -u review-server --since "-2min" --no-pager | grep -E "Traceback|ERROR" | tail          # nothing
     open /providers on a phone: a card's «моделі (N)» is folded; opening it draws 30 rows, the filters and a tap on a row work
  5. md5sum parity with `git show %(ref)s:<repo path>`; a second `python3 provider-models-list.py --apply` prints "already installed".
Rollback:  python3 provider-models-list.py --rollback --apply   then systemctl restart review-server; the rigcore package is rolled back separately: python3 devtools-stacks/rig-core/install --rollback --no-restart
"""
ROLLBACK_STEPS = "\nRolled back: the three files are the ones that were live before. Next:  systemctl restart review-server\n"


def md5_bytes(data):
    return hashlib.md5(data).hexdigest()


def md5_of(path):
    with io.open(path, "rb") as handle:
        return md5_bytes(handle.read())


def check_source(repo, data):
    """Refuse a source that does not parse: nothing is written from a broken file."""
    first = data.split(b"\n", 1)[0]
    if repo.endswith(".py") or (first.startswith(b"#!") and b"python" in first):
        compile(data.decode("utf-8"), repo, "exec")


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
        scratch = tempfile.mkdtemp(prefix="provider-models-list-src-")
        raw = sys.stdin.buffer if args.source_tar == "-" else io.open(args.source_tar, "rb")
        with tarfile.open(fileobj=raw, mode="r|*") as archive:
            try:
                archive.extractall(scratch, filter="data")           # Python 3.12+: no absolute paths, no links out
            except TypeError:
                archive.extractall(scratch)
        return scratch
    return args.source_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def rollback(root, apply):
    for _repo, live, _from, _to, _mode in reversed(ORDER):
        real = root + live
        backup = real + ".bak-" + SLUG
        what = "restore the backup" if os.path.exists(backup) else "no backup: nothing to undo"
        print("%s: %s" % (real, what if apply else "would " + what))
        if apply and os.path.exists(backup):
            shutil.copy2(backup, real)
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
    unfilled = [repo for repo, _live, old, new, _mode in ORDER if not (HEX.match(old) and HEX.match(new))]
    if unfilled:
        sys.exit("the 'from' / 'to' md5 constants of this script are not filled in yet for: %s" % ", ".join(unfilled))
    source = source_tree(args)
    plan, refused = [], []
    for repo, live, old, new, mode in ORDER:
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
            sys.exit("%s does not exist - this is not the host this change was written for" % real)
        have = md5_of(real)
        if have == want:
            state = "done"
        elif have == old:
            state = "todo"
        else:
            state = "drifted"
            refused.append("%s (md5 %s: neither %s nor %s)" % (real, have, old[:8], want[:8]))
        print("%s: md5 %s -> %s  %s" % (real, have, want, {"done": "already installed", "todo": "to install", "drifted": "DRIFTED"}[state]))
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
