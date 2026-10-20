#!/usr/bin/env python3
"""Owner decision, 2026-09-21: quiet hours belong on `rig-notify`, not on `rig-autodispatch`.

A room working at night disturbs nobody; a phone lighting up at 03:00 does. So `rig-autodispatch` lost
its 20:00-04:00 UTC gate (see `.rig-autodispatch-quiet-hours-move-to-notify.py`) and this rig-notify gained
one instead - the single channel every guard on this rig already funnels through (`model-guard`,
`model-daily-cap`, `litellm-reload`, `rig-idle-alarm`, `rig-autodispatch`, and others).

A message that arrives during quiet hours is written to `/var/lib/rig-notify/queue.json` with its own
timestamp instead of sent. The first call to this program once quiet hours end flushes the whole queue as
one digest (split only if Telegram's length limit forces it) - this rig's own rule, "never silently drop
information a person would want", applied to notifications the same way it is applied everywhere else.
`--urgent` skips the queue and also flushes any backlog, because something worth interrupting quiet hours
for is not something to batch for the morning; `--self-test` skips the queue for its own message (a
manual reachability check should not also dump the night's backlog) but does not suppress a flush that
was already due. A `--flush` verb checks-and-flushes-if-due with no new message, for ops and testing.

The local source (`devtools-stacks/litellm/rig-notify`) already carries this change, verified against a
network-free harness (queue/flush/digest/split/clear-on-success/never-drop-on-failure, ~30 assertions) and
a live run on the devtools host itself using a syntactically-valid but unowned chat id via `--to`, which
proved a real Telegram round trip, real cross-process queue persistence on disk, and left
`/var/lib/rig-notify/{kinds,sent}.json` byte-identical before and after. This script's job is only
installing the already-verified source: backup, scp, syntax-check, install with the original mode, verify.

Idempotent: a no-op once the live file already defines `flush_queue`.
"""
import ast
import os
import subprocess
import sys

HOST = "root@192.168.1.232"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/litellm/rig-notify"
REMOTE = "/usr/local/bin/rig-notify"
BAK = REMOTE + ".bak-quiet-hours-queue"
MARKER = "def flush_queue("


def ssh(cmd, timeout=60):
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                            "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=timeout)


def main():
    src = open(LOCAL, encoding="utf-8").read()
    if MARKER not in src:
        print("local source at %s does not look like the patched version - refusing to install"
              % LOCAL, file=sys.stderr)
        return 1
    ast.parse(src)

    live = ssh("grep -c '%s' %s || true" % (MARKER, REMOTE))
    if live.stdout.strip() not in ("0", ""):
        print("already installed live, nothing to do")
        return 0

    mode = ssh("stat -c %a " + REMOTE)
    if mode.returncode != 0:
        print("could not read the live file: " + mode.stderr, file=sys.stderr)
        return 1
    mode = mode.stdout.strip()

    if ssh("cp -p %s %s" % (REMOTE, BAK)).returncode != 0:
        print("backup failed", file=sys.stderr)
        return 1

    tmp = "/tmp/rig-notify.quiet-hours-queue"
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

    after = ssh("grep -c '%s' %s || true" % (MARKER, REMOTE)).stdout.strip()
    if after != "1":
        print("post-install verify failed (marker count=%r)" % after, file=sys.stderr)
        return 1
    in_bak = ssh("grep -c '%s' %s || true" % (MARKER, BAK)).stdout.strip()
    if in_bak not in ("0", ""):
        print("the backup already carries the change - refusing", file=sys.stderr)
        return 1
    diff_ok = ssh("cmp -s %s %s; echo $?" % (REMOTE, BAK)).stdout.strip()
    if diff_ok == "0":
        print("live file is byte-identical to the backup after install - refusing", file=sys.stderr)
        return 1

    print("installed and verified: %s now queues during quiet hours and flushes as a digest; "
          "backup at %s" % (REMOTE, BAK))
    print("no daemon to restart - rig-notify is invoked per-call by every guard, effective immediately")
    return 0


if __name__ == "__main__":
    sys.exit(main())
