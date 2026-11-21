#!/usr/bin/env python3
"""A dispatch whose key mint fails takes the room down with it instead of leaving it keyless.

Measured 2026-09-16 08:59:14 UTC: `room key NOT minted d1497bf6 -> POST /key/generate -> [Errno 111]
Connection refused`, and one second later the same dispatch reported `ok: True`. The room ran the whole
task on the gateway's shared credential - no per-room budget, no rpm limit of its own, and no spend row
naming it. `room-outcome-audit` then said so 75 times across three rooms (`room <id> is running without
a key of its own`), which is the rig noticing after the fact what the dispatch decided to allow.

Aborting is only reasonable now that a refused connection is retried properly. Since 2026-09-21,
`room_keys.call()` retries connection-level failures four times over ~14s (sized to two measured gateway
restarts, 10s and 12s), and `mint()` retries the whole generate six times on top of that. A mint that
still fails means the gateway is genuinely unreachable - and a room dispatched into that has nothing to
run on anyway, so leaving it alive buys nothing and costs attribution.

The room is already created when the mint runs (deliberately: the brief is sent after the key is
installed, because `switch_llm` is first-write-wins per usage_id and a room that has already made its
first call would keep the shared key silently). So the abort deletes that conversation before returning.

Not touched: a host where `room_keys` is not installed at all. That is a deployment property rather than
a failure, and refusing every dispatch there would brick the rig for no gain.

Idempotent: a no-op once the marker is present.
"""
import ast
import os
import subprocess
import sys

HOST = "root@192.168.1.232"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/host-scripts/review-server"
REMOTE = "/usr/local/bin/review-server"
BAK = REMOTE + ".bak-no-keyless-room"
MARKER = "def drop_room("

HELPER = '''

def drop_room(cid, why):
    """Delete a conversation this dispatch created and is no longer going to use. True when it went.

    Used when the room cannot be given its own gateway key: a room without one runs on the shared
    credential, which is what the rig then complains about for the rest of the task while being unable to
    do anything about it. Better to have no room than a room nobody can account for.
    """
    try:
        request = urllib.request.Request(CANVAS + "/api/conversations/" + str(cid), method="DELETE")
        with urllib.request.urlopen(request, timeout=60) as response:
            response.read()
        note_action("room deleted after a failed key mint", str(cid)[:8], why[:160])
        return True
    except Exception as error:                                     # noqa: BLE001
        note_action("room could NOT be deleted after a failed key mint", str(cid)[:8],
                    "%s (the mint said: %s)" % (str(error)[:90], why[:90]))
        return False

'''

OLD = '''    keyed, key_why = "", (ROOM_KEYS_WHY or "room_keys is not installed on this host")
    value = ""
    if room_keys is not None:
        key_why = ""
        try:
            value, alias = room_keys.mint(cid, task, project)
        except Exception as error:                                 # noqa: BLE001
            value, alias, key_why = "", "", str(error)[:200]
'''

NEW = '''    keyed, key_why = "", (ROOM_KEYS_WHY or "room_keys is not installed on this host")
    value = ""
    if room_keys is not None:
        key_why = ""
        try:
            value, alias = room_keys.mint(cid, task, project)
        except Exception as error:                                 # noqa: BLE001
            value, alias, key_why = "", "", str(error)[:200]
        if not value:
            # A keyless room is not a lesser room, it is an unaccountable one - no budget of its own, no
            # rpm limit, and no spend row that names it. `mint` has already retried the generate six
            # times, and `call` retried each attempt's connection four more, so reaching here means the
            # gateway is genuinely unreachable and this room would have nothing to run on regardless.
            drop_room(cid, key_why or "the mint returned no key")
            return {"ok": False,
                    "error": ("no key could be minted for this room, so it was not started: %s"
                              % (key_why or "the gateway returned no key"))[:200]}, 502
'''


def main():
    src = open(LOCAL, encoding="utf-8").read()
    if MARKER in src:
        print("local source already patched")
    else:
        if src.count(OLD) != 1:
            print("the mint block is not where it was expected (%d matches) - aborting"
                  % src.count(OLD), file=sys.stderr)
            return 1
        anchor = "\ndef dispatch_task(task, project):"
        if anchor not in src:
            print("dispatch_task anchor missing - aborting", file=sys.stderr)
            return 1
        src = src.replace(anchor, "\n" + HELPER + "\ndef dispatch_task(task, project):", 1)
        src = src.replace(OLD, NEW, 1)
        ast.parse(src)
        open(LOCAL, "w", encoding="utf-8").write(src)
        print("local source patched")

    ast.parse(open(LOCAL, encoding="utf-8").read())

    def ssh(cmd):
        return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                               "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=120)

    live = ssh("grep -c '%s' %s || true" % (MARKER, REMOTE)).stdout.strip()
    if live.isdigit() and int(live) > 0:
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

    tmp = "/tmp/review-server.no-keyless-room"
    up = subprocess.run(["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY,
                         LOCAL, "%s:%s" % (HOST, tmp)], capture_output=True, text=True, timeout=180)
    if up.returncode != 0:
        print("scp failed: " + up.stderr, file=sys.stderr)
        return 1

    check = "python3 -c " + repr("import ast; ast.parse(open('%s').read())" % tmp)
    install = ssh("%s && chmod %s %s && mv %s %s" % (check, mode, tmp, tmp, REMOTE))
    if install.returncode != 0:
        print("install failed: " + install.stderr, file=sys.stderr)
        return 1

    after = ssh("grep -c '%s' %s || true" % (MARKER, REMOTE)).stdout.strip()
    if not after.isdigit() or int(after) < 1:
        print("post-install verify failed", file=sys.stderr)
        return 1
    in_bak = ssh("grep -c '%s' %s || true" % (MARKER, BAK)).stdout.strip()
    if not in_bak.isdigit() or int(in_bak) != 0:
        print("the backup already carries the change - refusing", file=sys.stderr)
        return 1

    restart = ssh("systemctl restart review-server.service && systemctl is-active review-server.service")
    if restart.stdout.strip() != "active":
        print("restart did not come back active: %s %s" % (restart.stdout, restart.stderr), file=sys.stderr)
        return 1

    print("installed, verified, review-server.service restarted and active")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
