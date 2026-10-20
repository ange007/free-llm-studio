#!/usr/bin/env python3
"""Owner decision, 2026-09-21: quiet hours were backwards on `rig-autodispatch`.

A room working at night disturbs nobody - that is the whole point of a scheduler that starts work by
itself. What actually needed quiet hours was never the dispatch, it was a Telegram message landing at
03:00. So this removes the 20:00-04:00 UTC gate from `rig-autodispatch` (every other guard - the daily
cap, the budget check, concurrency, project cool-offs, the 45-minute gap - is untouched) and relies on the
matching gate now added to `rig-notify` (see `.rig-notify-quiet-hours-queue.py`) to hold *notifications*
instead of holding the work.

The local source (`devtools-stacks/host-scripts/rig-autodispatch`) already carries this change; this
script's job is installing it on the devtools host (192.168.1.232) the same way every other patch here
does: backup, scp, syntax-check, install with the original mode, verify the live file changed and now
lacks the gate.

Idempotent: a no-op once the live file already lacks `AUTODISPATCH_QUIET_FROM_UTC`.
"""
import ast
import os
import subprocess
import sys

HOST = "root@192.168.1.232"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/host-scripts/rig-autodispatch"
REMOTE = "/usr/local/bin/rig-autodispatch"
BAK = REMOTE + ".bak-drop-quiet-hours"
GONE_MARKER = "AUTODISPATCH_QUIET_FROM_UTC"                # must NOT be present once patched
DONE_MARKER = "No quiet hours here on purpose"              # must be present once patched


def ssh(cmd, timeout=60):
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                            "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=timeout)


def main():
    src = open(LOCAL, encoding="utf-8").read()
    if GONE_MARKER in src or DONE_MARKER not in src:
        print("local source at %s does not look like the patched version - refusing to install"
              % LOCAL, file=sys.stderr)
        return 1
    ast.parse(src)

    live = ssh("grep -c '%s' %s || true" % (GONE_MARKER, REMOTE))
    count = live.stdout.strip()
    if count == "0":
        already = ssh("grep -c '%s' %s || true" % (DONE_MARKER, REMOTE)).stdout.strip()
        if already == "1":
            print("already installed live (no quiet-hours gate, decision comment present), nothing to do")
            return 0

    mode = ssh("stat -c %a " + REMOTE)
    if mode.returncode != 0:
        print("could not read the live file: " + mode.stderr, file=sys.stderr)
        return 1
    mode = mode.stdout.strip()

    if ssh("cp -p %s %s" % (REMOTE, BAK)).returncode != 0:
        print("backup failed", file=sys.stderr)
        return 1

    tmp = "/tmp/rig-autodispatch.drop-quiet-hours"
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

    after_gone = ssh("grep -c '%s' %s || true" % (GONE_MARKER, REMOTE)).stdout.strip()
    after_done = ssh("grep -c '%s' %s || true" % (DONE_MARKER, REMOTE)).stdout.strip()
    if after_gone != "0" or after_done != "1":
        print("post-install verify failed (gone marker count=%r, done marker count=%r)"
              % (after_gone, after_done), file=sys.stderr)
        return 1
    bak_gone = ssh("grep -c '%s' %s || true" % (GONE_MARKER, BAK)).stdout.strip()
    if bak_gone != "1":
        print("the backup does not carry the old gate - refusing (would mean nothing actually changed)",
              file=sys.stderr)
        return 1

    print("installed and verified: %s no longer has a quiet-hours gate; backup at %s" % (REMOTE, BAK))
    print("nothing to restart - rig-autodispatch runs from rig-autodispatch.timer, picked up next tick")
    return 0


if __name__ == "__main__":
    sys.exit(main())
