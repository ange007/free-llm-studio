#!/usr/bin/env python3
"""docs/TASKS/proposed/rig-autodispatch-2026-09-21-the-eligible-pool-only-ever-shrinks.md: measured
2026-09-21, 10 of 32 open tasks were already permanently ineligible for `rig-autodispatch` because
`room-outcome-audit` marked them `told`/`retried`/`replaced` and nothing ever cleared a mark - the
eligible pool could only shrink. `rig-autodispatch`'s own fix reads a person's `cleared_on:` in the task
file and compares it against *when* the mark was written, so it needs that mark to carry a time. Before
this, `told[task]`/`retried[task]`/`replaced[task]` were bare cid strings with no time on them at all.

This installs the source of truth for that timestamp: `told[task] = cid` becomes
`told[task] = {"cid": cid, "at": time.time()}` (and the same for `retried`/`replaced`), via a new `mark()`
helper. The two places that compared a stored value against a cid for equality (`retried.get(task) != cid`
gating the once-only lane retry, `told.get(task) == cid` gating the once-only "produced nothing" notice)
are read through a matching `_mark_cid()` helper, because a dict is never `== cid` or `!= cid` the way the
old bare string was - those two comparisons would otherwise silently always take the "not yet" branch and
the once-per-task guards they exist for would stop working. A mark written before this change (every entry
live on 2026-09-21) is still a bare cid; `_mark_cid()` and `rig-autodispatch`'s own reader both handle that
shape too, reading its unknown age as "at": 0.0 rather than refusing to read it.

Idempotent: a no-op once the live file already defines `_mark_cid`.
"""
import ast
import os
import subprocess
import sys

HOST = "root@192.168.1.232"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/host-scripts/room-outcome-audit"
REMOTE = "/usr/local/bin/room-outcome-audit"
BAK = REMOTE + ".bak-marks-carry-a-timestamp"
DONE_MARKER = "def _mark_cid(value):"                        # must be present once patched


def ssh(cmd, timeout=60):
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                            "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=timeout)


def main():
    src = open(LOCAL, encoding="utf-8").read()
    if DONE_MARKER not in src:
        print("local source at %s does not look like the patched version - refusing to install"
              % LOCAL, file=sys.stderr)
        return 1
    ast.parse(src)

    already = ssh("grep -c %r %s || true" % (DONE_MARKER, REMOTE))
    if already.stdout.strip() not in ("", "0"):
        print("already installed live (%s carries %r), nothing to do" % (REMOTE, DONE_MARKER))
        return 0

    mode = ssh("stat -c %a " + REMOTE)
    if mode.returncode != 0:
        print("could not read the live file: " + mode.stderr, file=sys.stderr)
        return 1
    mode = mode.stdout.strip()

    if ssh("cp -p %s %s" % (REMOTE, BAK)).returncode != 0:
        print("backup failed", file=sys.stderr)
        return 1

    tmp = "/tmp/room-outcome-audit.marks-carry-a-timestamp"
    up = subprocess.run(["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY,
                         LOCAL, "%s:%s" % (HOST, tmp)], capture_output=True, text=True, timeout=60)
    if up.returncode != 0:
        print("scp failed: " + up.stderr, file=sys.stderr)
        return 1

    check = "python3 -c " + repr("import ast; ast.parse(open('%s').read())" % tmp)
    install = ssh("%s && chmod %s %s && mv %s %s" % (check, mode, tmp, tmp, REMOTE))
    if install.returncode != 0:
        print("install failed: " + install.stderr, file=sys.stderr)
        return 1

    after = ssh("grep -c %r %s || true" % (DONE_MARKER, REMOTE)).stdout.strip()
    if after != "1":
        print("post-install verify failed (marker count=%r)" % after, file=sys.stderr)
        return 1
    bak_marker = ssh("grep -c %r %s || true" % (DONE_MARKER, BAK)).stdout.strip()
    if bak_marker not in ("", "0"):
        print("the backup already carries the new marker - refusing (would mean nothing actually "
              "changed)", file=sys.stderr)
        return 1

    print("installed and verified: %s now carries %r; backup at %s" % (REMOTE, DONE_MARKER, BAK))
    print("nothing to restart - room-outcome-audit runs from room-outcome-audit.timer, picked up next "
          "tick; `/usr/local/bin/room-outcome-audit` by hand runs one pass immediately")
    return 0


if __name__ == "__main__":
    sys.exit(main())
