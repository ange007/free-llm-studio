#!/usr/bin/env python3
"""docs/TASKS/proposed/rig-autodispatch-2026-09-21-the-eligible-pool-only-ever-shrinks.md: measured
2026-09-21 16:46 UTC, 10 of 32 open tasks were permanently ineligible for `rig-autodispatch` because
`room-outcome-audit` had marked them `told`/`retried`/`replaced`, and nothing in the rig ever cleared a
mark - the eligible pool could only shrink. Re-measured while this was being written, ~21:00 UTC the same
day: 11 (`vicus-arch-46-task-edit-split` had been marked since the task was filed), on a pool that had
also grown to 35 open tasks as new ones were filed - the shrink is real and ongoing, not a one-off count.

This installs the other half: `judge_task()` now reads a `cleared_on:` line in the task file's own front
matter (a person edits the file they were already reading, the same mechanism `blocked_on:` already uses)
and compares its date against the time `room-outcome-audit` wrote the mark it is clearing - which required
`room-outcome-audit` to start dating its marks first (`.room-outcome-audit-marks-carry-a-timestamp.py`,
installed alongside this). A `cleared_on:` dated before the mark does not count, so a task that fails again
after being cleared goes right back to refusing until cleared again - no mark ages out on a clock, and a
re-admission is never silent: it prints on its own line and tells `rig-notify`, marked
`rig-autodispatch/1` and dated, this rig's own convention for an automated action. Every run also now
prints a pool summary (eligible / held / audit-excluded / other) - the count the filed task asked for and
this scheduler never had, computed from work this file already does on every tick that is not fleet-full,
now also on the tick that is (busy is the normal state here, not the exception, so the old code very
rarely reached the task-enumeration loop that summary is built from).

Idempotent: a no-op once the live file already defines `CLEARED_ON_RE`.
"""
import ast
import os
import subprocess
import sys

HOST = "root@192.168.1.232"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/host-scripts/rig-autodispatch"
REMOTE = "/usr/local/bin/rig-autodispatch"
BAK = REMOTE + ".bak-clears-an-audit-mark"
DONE_MARKER = "CLEARED_ON_RE"                                 # must be present once patched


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

    tmp = "/tmp/rig-autodispatch.clears-an-audit-mark"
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
    if not after.isdigit() or int(after) < 1:
        print("post-install verify failed (marker count=%r)" % after, file=sys.stderr)
        return 1
    bak_marker = ssh("grep -c %r %s || true" % (DONE_MARKER, BAK)).stdout.strip()
    if bak_marker not in ("", "0"):
        print("the backup already carries the new marker - refusing (would mean nothing actually "
              "changed)", file=sys.stderr)
        return 1

    print("installed and verified: %s now carries %r; backup at %s" % (REMOTE, DONE_MARKER, BAK))
    print("nothing to restart - rig-autodispatch runs from rig-autodispatch.timer, picked up next tick; "
          "`rig-autodispatch --dry-run` by hand shows the effect immediately")
    return 0


if __name__ == "__main__":
    sys.exit(main())
