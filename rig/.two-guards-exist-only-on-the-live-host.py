#!/usr/bin/env python3
"""rig-canvas-2026-09-23-two-guards-the-dispatcher-runs-exist-only-on-the-live-host: oh-provision
installs every guard hooks-dispatch.py loads, not four of six.

Measured 2026-09-23: hooks-dispatch.py's ORDER names deny-shared-checkout-writes, deny-git-writes,
deny-db-reset, dedupe-reads, big-read-guard and skill-on-tool. LXC 109 /root/.openhands-canvas/hooks/
held all six; devtools-stacks/canvas-workspace/ had no deny-db-reset.py and no skill-on-tool.py, and
oh-provision's install list (extended in c6e1fb6 for git-guard.py) did not name them. The dispatcher is
fail-open per guard (`dispatch: %s не завантажився` on stderr, the call proceeds), so a rig provisioned
from the repository ran with no database-reset guard and nobody was told.

The two files are now in the repository as byte-for-byte copies of the live ones (md5 47484d86...
deny-db-reset.py, 5b819bc2... skill-on-tool.py). This adds them to the list that installs into the
hooks directory, 0755 like the other four; without it they would fall through to the catch-all and land
0644 in /root/canvas-workspace, where hooks-dispatch.py does not look.

  python3 .two-guards-exist-only-on-the-live-host.py /usr/local/bin/oh-provision

Idempotent: a second run finds the new list and writes nothing. Exits non-zero on a missed anchor.
"""
import os
import shutil
import subprocess
import sys
import tempfile

SLUG = "two-guards-exist-only-on-the-live-host"
OLD = '''    # The pre_tool_use guards live where hooks.json's dispatcher loads them from. git-guard.py is the
    # layer under them that git itself runs (see the hooksPath step after this loop).
    deny-git-writes.py|deny-shared-checkout-writes.py|hooks-dispatch.py|dedupe-reads.py|big-read-guard.py|git-guard.py)
'''
NEW = '''    # The pre_tool_use guards live where hooks.json's dispatcher loads them from. git-guard.py is the
    # layer under them that git itself runs (see the hooksPath step after this loop). Every name in
    # hooks-dispatch.py's ORDER must be here: the dispatcher skips a guard it cannot load and says so
    # only on stderr, so deny-db-reset and skill-on-tool - live on LXC 109 since August, in no
    # repository until 2026-09-23 - were simply absent from every rig provisioned from it.
    deny-git-writes.py|deny-shared-checkout-writes.py|deny-db-reset.py|hooks-dispatch.py|dedupe-reads.py|big-read-guard.py|skill-on-tool.py|git-guard.py)
'''
ASSERT = "|deny-db-reset.py|hooks-dispatch.py|dedupe-reads.py|big-read-guard.py|skill-on-tool.py|git-guard.py)\n" \
         "                        act \"$base\" install -D -m 0755 \"$f\" /root/.openhands-canvas/hooks/\"$base\" ;;"


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: %s <path to oh-provision>" % sys.argv[0])
    path = sys.argv[1]
    with open(path, encoding="utf-8", newline="") as fh:
        text = fh.read()
    if NEW in text:
        print("already applied: %s" % path)
        return 0
    n = text.count(OLD)
    if n != 1:
        sys.exit("FAIL: anchor found %d times in %s" % (n, path))
    new = text.replace(OLD, NEW, 1)
    mode = os.stat(path).st_mode & 0o7777
    fd, tmp = tempfile.mkstemp(prefix=".%s." % SLUG, dir=os.path.dirname(os.path.abspath(path)))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(new)
        chk = subprocess.run(["bash", "-n", tmp], capture_output=True, text=True, check=False)
        if chk.returncode != 0:
            sys.exit("FAIL: bash -n: %s" % chk.stderr.strip())
        os.chmod(tmp, mode)
        shutil.copy2(path, path + ".bak-" + SLUG)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    with open(path, encoding="utf-8", newline="") as fh:
        after = fh.read()
    if ASSERT not in after:
        sys.exit("FAIL: post-install assertion missing")
    if (os.stat(path).st_mode & 0o7777) != mode:
        sys.exit("FAIL: mode changed on %s" % path)
    print("patched %s, backup %s.bak-%s" % (path, path, SLUG))
    return 0


if __name__ == "__main__":
    sys.exit(main())
