#!/usr/bin/env python3
"""docs/TASKS (owner-filed, no task file - a direct owner decision, 2026-09-26): measured 2026-09-26,
from 2026-09-24 to 2026-09-26 `rig-autodispatch` refused *every* tick with "refusing: every lane this may
use is taken (4 of 2)". The four rooms `BUSY_STATES = ("running", "idle", "paused", "stuck")` counted as
"using a lane": a runaway pilot room `running` for 58 h (4,134 calls - real finished rooms over the same
window ran 27-621 calls), two reviewer rooms the bridge created `idle` and never started (0 calls, ~49 h),
and one real room `paused` for 22 h (a person's own decision, not a lane in use). `BUSY_STATES` was doing
two jobs at once - the project lock (one open room per project) and the fleet cap (MAX_ACTIVE == 2, how
many rooms use a model lane right now) - and only the first job wants `idle`/`paused` counted.

This installs the owner's split. `LANE_STATES = ("running",)` now answers the fleet cap alone; `BUSY_STATES`
is unchanged and still answers the project lock. `stuck` is judged per room rather than assumed either way:
`stuck_still_calling()` reads the same `calls`/`updated` fields `room-outcome-audit` already trusts (whose
own docstrings call a `stuck` room dead - "there is no call in flight to interrupt or wait out") and only
stops counting a `stuck` room once a *later* tick finds its `calls` and `updated` both unchanged from the
tick before - proof across a full cycle, not a guess from the word alone; a `stuck` room seen for the first
time is still counted, the conservative direction. Every tick now prints both halves by name: "lanes in use:
N of 2 (...)" and "projects locked: ...".

Stale rooms are reported, never touched. `stale_room()` flags an `idle` room with 0 calls past
`STALE_IDLE_MIN` (60 min - ten times the 1-4 minute create-to-first-call latency measured live on
`726380ef`/`720bd730`/`19efc4d4` while this was being written, two orders of magnitude under the ~49 h the
incident's own idle rooms sat unflagged) and a `running` room past `RUNAWAY_CALLS` (1500 - above the 27-621
calls real finished rooms made, below the runaway's 4,134) or `RUNAWAY_HOURS` (96 h - past the 65.4 h longest
real room, `0b043ca4`/621 calls; wall time alone would have missed the runaway, which ran only 58 h, *less*
than that longest legitimate room). Each flagged room is told to `rig-notify --category rooms` once (dedup
key `stale-<cid>`, `every_h=24*365`) and printed on every tick it is still true - never stopped, never
deleted; the report is the fix for now.

Idempotent: a no-op once the live file already defines `LANE_STATES`.
"""
import ast
import os
import subprocess
import sys

HOST = "root@192.168.1.232"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/host-scripts/rig-autodispatch"
REMOTE = "/usr/local/bin/rig-autodispatch"
BAK = REMOTE + ".bak-busy-is-not-spending-a-lane"
DONE_MARKER = "LANE_STATES"                                    # must be present once patched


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
    owner = ssh("stat -c %U:%G " + REMOTE)
    owner = owner.stdout.strip() if owner.returncode == 0 else ""

    if ssh("cp -p %s %s" % (REMOTE, BAK)).returncode != 0:
        print("backup failed", file=sys.stderr)
        return 1
    bak_marker = ssh("grep -c %r %s || true" % (DONE_MARKER, BAK)).stdout.strip()
    if bak_marker not in ("", "0"):
        print("the backup already carries the new marker - refusing (would mean nothing actually "
              "changed)", file=sys.stderr)
        return 1

    tmp = "/tmp/rig-autodispatch.busy-is-not-spending-a-lane"
    up = subprocess.run(["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY,
                         LOCAL, "%s:%s" % (HOST, tmp)], capture_output=True, text=True, timeout=60)
    if up.returncode != 0:
        print("scp failed: " + up.stderr, file=sys.stderr)
        return 1

    check = "python3 -c " + repr("import ast; ast.parse(open('%s').read())" % tmp)
    install = ssh("%s && chmod %s %s%s && mv %s %s" % (
        check, mode, tmp, (" && chown %s %s" % (owner, tmp)) if owner else "", tmp, REMOTE))
    if install.returncode != 0:
        print("install failed: " + install.stderr, file=sys.stderr)
        return 1

    after = ssh("grep -c %r %s || true" % (DONE_MARKER, REMOTE)).stdout.strip()
    if not after.isdigit() or int(after) < 1:
        print("post-install verify failed (marker count=%r)" % after, file=sys.stderr)
        return 1
    newmode = ssh("stat -c %a " + REMOTE).stdout.strip()
    if newmode != mode:
        print("mode drifted: was %s, now %s" % (mode, newmode), file=sys.stderr)
        return 1

    print("installed and verified: %s now carries %r; mode %s preserved; backup at %s"
          % (REMOTE, DONE_MARKER, newmode, BAK))
    print("nothing to restart - rig-autodispatch runs from rig-autodispatch.timer, picked up next tick; "
          "`rig-autodispatch --dry-run` by hand shows the effect immediately")
    return 0


if __name__ == "__main__":
    sys.exit(main())
