#!/usr/bin/env python3
"""Widen room_keys.mint()'s retry window so it outlasts a real litellm.service restart.

Measured live 2026-09-16, room `d1497bf6`: a gateway restart's dead window (systemd `Stopped` to
Uvicorn actually listening) was ~12s. `mint()`'s old retry - MINT_VERIFY_ATTEMPTS=4,
MINT_VERIFY_BACKOFF=(1, 2, 4), ~7s total - gave up inside that window and the room was dispatched
keyless. New: 6 attempts, backoff (1, 2, 3, 5, 8), ~19s total - comfortably past both the observed
12s gap and the already-documented 15s TimeoutStopSec restart cap two paragraphs above the constants.
See docs/TASKS/proposed/rig-panel-2026-09-16-a-failed-key-mint-dispatches-the-room-anyway.md.

Idempotent: safe to run twice, installs only if the live file doesn't already have the new values.
"""
import ast
import hashlib
import os
import shutil
import subprocess
import sys

HOST = "root@192.168.1.232"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL_SRC = "/home/ange007/Domains/free-llm/devtools-stacks/host-scripts/room_keys.py"
REMOTE_PATH = "/usr/local/lib/free-llm/room_keys.py"
BAK_SUFFIX = ".bak-every-call-survives-a-restart"
NEW_MARKER = "CALL_ATTEMPTS"


def ssh(cmd):
    return subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY, HOST, cmd],
        capture_output=True, text=True, timeout=30)


def scp(local, remote):
    return subprocess.run(
        ["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY, local, "%s:%s" % (HOST, remote)],
        capture_output=True, text=True, timeout=30)


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def main():
    src = open(LOCAL_SRC).read()
    ast.parse(src)                                                    # syntax check before install
    if NEW_MARKER not in src:
        print("local source missing expected change - aborting", file=sys.stderr)
        return 1

    already = ssh("grep -c '%s' %s || true" % (NEW_MARKER, REMOTE_PATH))
    if already.stdout.strip() == "1":
        print("already installed, nothing to do")
        return 0

    got = ssh("cat %s" % REMOTE_PATH)
    if got.returncode != 0:
        print("could not read live file: %s" % got.stderr, file=sys.stderr)
        return 1
    live_before = got.stdout

    tmp_local = "/tmp/room_keys.py.live-before-check"
    open(tmp_local, "w").write(live_before)

    backup = ssh("cp -p %s %s%s && stat -c %%a %s" % (REMOTE_PATH, REMOTE_PATH, BAK_SUFFIX, REMOTE_PATH))
    if backup.returncode != 0:
        print("backup failed: %s" % backup.stderr, file=sys.stderr)
        return 1
    mode = backup.stdout.strip().splitlines()[-1]

    tmp_remote = "/tmp/room_keys.py.new-mint-retry-window"
    up = scp(LOCAL_SRC, tmp_remote)
    if up.returncode != 0:
        print("scp failed: %s" % up.stderr, file=sys.stderr)
        return 1

    install = ssh(
        "python3 -c \"import ast; ast.parse(open('%s').read())\" && "
        "chmod %s %s && mv %s %s" % (tmp_remote, mode, tmp_remote, tmp_remote, REMOTE_PATH))
    if install.returncode != 0:
        print("install failed: %s" % install.stderr, file=sys.stderr)
        return 1

    #  counts lines, and a marker that appears more than once is not a failure - the first
    # version of this check demanded exactly "1" and called a correct install broken.
    verify = ssh("grep -c '%s' %s || true" % (NEW_MARKER, REMOTE_PATH))
    if not verify.stdout.strip().isdigit() or int(verify.stdout.strip()) < 1:
        print("post-install verify failed - installed content missing the change", file=sys.stderr)
        return 1
    diffed = ssh("grep -c '%s' %s%s || true" % (NEW_MARKER, REMOTE_PATH, BAK_SUFFIX))
    if diffed.stdout.strip() != "0":
        print("backup already had the new marker - refusing, something is off", file=sys.stderr)
        return 1

    restart = ssh("systemctl restart review-server.service && systemctl is-active review-server.service")
    if restart.stdout.strip() != "active":
        print("restart did not come back active: %s %s" % (restart.stdout, restart.stderr), file=sys.stderr)
        return 1

    print("installed, verified, review-server.service restarted and active")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
