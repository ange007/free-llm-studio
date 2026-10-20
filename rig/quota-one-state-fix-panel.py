#!/usr/bin/env python3
"""quota-one-state-fix-panel: the /providers description of «остання надія» says what the mark saves, for the panel host (LXC 109).

The toggle's text said it was about PAID money only. Last chance is for any scarce resource used only once the ordinary lanes have
failed: paid models (to save money) AND a free provider with a small allowance (a month's few hundred requests, a trial key: to
save quota). The page now says which, per provider, derived from the gateway's quota (`quota.scarce`) and the paid state, and shows
a «береже: гроші | квоту» line. Installs providers.html only; the 'from' md5 is the file quota-one-state-panel.py installed.

Writes only with --apply, first backup `<file>.bak-quota-fix-panel`, "already installed" on a second run, --rollback restores. The page
is read per request: nothing to restart.

Usage:  python3 quota-one-state-fix-panel.py [--source-dir DIR | --source-tar PATH|-] [--root DIR] [--apply]
        python3 quota-one-state-fix-panel.py --rollback [--root DIR] [--apply]
"""
import argparse
import hashlib
import io
import os
import shutil
import sys
import tarfile
import tempfile

SLUG = "quota-fix-panel"
FILES = [("devtools-stacks/review-panel/pages/providers.html", "/usr/local/share/review-panel/pages/providers.html",
          ("cd42a9daf987baca4c8c9eb7a7a88674",))]
STEPS = "\nInstalled. Nothing to restart: reload /providers and open a card; the last-chance switch names what it saves.\n"


def md5_bytes(data):
    return hashlib.md5(data).hexdigest()


def write(real, data):
    backup = real + ".bak-" + SLUG
    if os.path.exists(real) and not os.path.exists(backup):
        shutil.copy2(real, backup)
    mode = os.stat(real).st_mode & 0o7777
    tmp = real + ".tmp-" + SLUG
    with io.open(tmp, "wb") as handle:
        handle.write(data)
    os.chmod(tmp, mode)
    os.replace(tmp, real)


def source_tree(args):
    if args.source_tar:
        scratch = tempfile.mkdtemp(prefix="quota-fix-panel-src-")
        raw = sys.stdin.buffer if args.source_tar == "-" else io.open(args.source_tar, "rb")
        with tarfile.open(fileobj=raw, mode="r|*") as archive:
            try:
                archive.extractall(scratch, filter="data")
            except TypeError:
                archive.extractall(scratch)
        return scratch
    return args.source_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--source-dir", default="")
    ap.add_argument("--source-tar", default="")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--rollback", action="store_true")
    args = ap.parse_args(argv)
    root = args.root.rstrip("/")
    if args.rollback:
        for _repo, live, _accepted in FILES:
            real = root + live
            backup = real + ".bak-" + SLUG
            have = os.path.exists(backup)
            print("%s: %s" % (real, ("restore the backup" if args.apply else "would restore the backup") if have
                              else "no backup: nothing to undo"))
            if args.apply and have:
                shutil.copy2(backup, real)
        return 0
    source = source_tree(args)
    plan, refused = [], []
    for repo, live, accepted in FILES:
        real = root + live
        src_path = os.path.join(source, *repo.split("/"))
        if not os.path.exists(src_path):
            sys.exit("%s is not in the source tree %s" % (repo, source))
        data = io.open(src_path, "rb").read()
        want = md5_bytes(data)
        if not os.path.exists(real):
            sys.exit("%s does not exist - this is not the panel host this change was written for" % real)
        have = md5_bytes(io.open(real, "rb").read())
        state = "done" if have == want else "todo" if have in accepted else "drifted"
        if state == "drifted":
            refused.append("%s (md5 %s: neither %s nor the one to install)" % (real, have, "/".join(a[:8] for a in accepted)))
        print("%s: md5 %s -> %s  %s" % (real, have, want, {"done": "already installed", "todo": "to install",
                                                          "drifted": "DRIFTED"}[state]))
        plan.append((real, data, state))
    if refused:
        sys.exit("refusing to install, nothing written:\n  " + "\n  ".join(refused))
    if all(state == "done" for _r, _d, state in plan):
        print("\nalready installed")
        return 0
    if not args.apply:
        print("\n(nothing was written: add --apply)")
        return 0
    for real, data, state in plan:
        if state != "done":
            write(real, data)
            print("%s: written (first backup %s.bak-%s)" % (real, real, SLUG))
    print(STEPS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
