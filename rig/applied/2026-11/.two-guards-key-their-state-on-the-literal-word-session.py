#!/usr/bin/env python3
"""Key dedupe-reads.py and big-read-guard.py on the room's real session_id, not the literal string "session".

Measured live 2026-09-21: a `pre_tool_use` payload on this rig has `event_type`, `tool_name`, `tool_input`,
`session_id`, `working_dir` - never `conversation_id` or `conversation`. Both guards look those two up
first and fall through to the literal string `"session"` every single time, so every room on the whole
rig has always shared one state file, `hooks-state/session.json` (32,923 bytes on disk, last written
2026-09-13 before this fix, immediately again once this was probed).

Proven by hand before touching anything: five `view` calls of the same file through `dedupe-reads.py`,
with a synthetic but *distinct* `session_id`, still hit a refusal on the third call - the per-path counter
had already been primed past the threshold by whatever every other room had ever read, not by this run.

The consequence is quiet because both guards fail open: `MAX_REFUSALS = 300` in dedupe-reads.py and
`MAX_REFUSALS = 10` in big-read-guard.py were written as a per-conversation ceiling ("only a real runaway
loop reaches it"), and pooled across the rig's whole history they are effectively always exhausted -
`big-read-guard` in particular has almost certainly refused nothing for a long time, ten refusals being a
single afternoon of real use.

Fix: `session_id` is checked first in both files, ahead of the `conversation_id`/`conversation` names kept
as forward-compatible fallbacks, with `"session"` as the absolute last resort for an event that carries
neither (still safer than crashing). Once this lands, every new conversation gets its own state file named
after its real id; the old pooled `session.json` is retired (renamed aside, not deleted, in case its
history is ever wanted) since nothing will read or write it again under the old key.

Idempotent: a no-op once the marker is present in both files.
"""
import ast
import os
import subprocess
import sys

HOST = "root@192.168.1.232"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LIVE_HOOK_DIR = "/root/.openhands-canvas/hooks"
LIVE_STATE_DIR = "/root/.openhands-canvas/hooks-state"

FILES = {
    "dedupe-reads.py": {
        "local": "/home/ange007/Domains/free-llm/devtools-stacks/canvas-workspace/dedupe-reads.py",
        "old": '    conv = str(event.get("conversation_id") or event.get("conversation") or "session")\n',
        "new": (
            '    # Measured 2026-09-21: this rig'"'"'s pre_tool_use payload has session_id, never\n'
            '    # conversation_id or conversation - so this used to fall to the literal string below on\n'
            '    # every single call, and every room on the rig shared one 300-refusal budget. session_id\n'
            '    # goes first now; the other two names stay as forward-compatible fallbacks.\n'
            '    conv = str(event.get("session_id") or event.get("conversation_id")\n'
            '               or event.get("conversation") or "session")\n'
        ),
    },
    "big-read-guard.py": {
        "local": "/home/ange007/Domains/free-llm/devtools-stacks/canvas-workspace/big-read-guard.py",
        "old": '    conv = str(event.get("conversation_id") or "session").replace("/", "_")[:64]\n',
        "new": (
            '    # Measured 2026-09-21: see dedupe-reads.py'"'"'s matching comment - conversation_id is\n'
            '    # never present here either, so all ten of this guard'"'"'s lifetime refusals were shared\n'
            '    # by the whole rig, not by one conversation.\n'
            '    conv = str(event.get("session_id") or event.get("conversation_id")\n'
            '               or "session").replace("/", "_")[:64]\n'
        ),
    },
}
MARKER = 'event.get("session_id")'


def ssh(cmd):
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                           "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=120)


def scp(local, remote):
    return subprocess.run(["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY,
                           local, "%s:%s" % (HOST, remote)], capture_output=True, text=True, timeout=120)


def main():
    for name, spec in FILES.items():
        local = spec["local"]
        src = open(local, encoding="utf-8").read()
        if MARKER in src:
            print("%s: local source already patched" % name)
        else:
            if src.count(spec["old"]) != 1:
                print("%s: expected line not found (or not unique) - aborting" % name, file=sys.stderr)
                return 1
            src = src.replace(spec["old"], spec["new"], 1)
            ast.parse(src)
            open(local, "w", encoding="utf-8").write(src)
            print("%s: local source patched" % name)
        ast.parse(open(local, encoding="utf-8").read())

        live = LIVE_HOOK_DIR + "/" + name
        bak = live + ".bak-per-conversation-key"

        already = ssh("grep -c '%s' %s || true" % (MARKER, live)).stdout.strip()
        if already.isdigit() and int(already) > 0:
            print("%s: already installed live, nothing to do" % name)
            continue

        mode = ssh("stat -c %a " + live)
        if mode.returncode != 0:
            print("%s: could not read the live file: %s" % (name, mode.stderr), file=sys.stderr)
            return 1
        mode = mode.stdout.strip()

        if ssh("cp -p %s %s" % (live, bak)).returncode != 0:
            print("%s: backup failed" % name, file=sys.stderr)
            return 1

        tmp = "/tmp/%s.per-conversation-key" % name
        up = scp(local, tmp)
        if up.returncode != 0:
            print("%s: scp failed: %s" % (name, up.stderr), file=sys.stderr)
            return 1

        check = "python3 -c " + repr("import ast; ast.parse(open('%s').read())" % tmp)
        install = ssh("%s && chmod %s %s && mv %s %s" % (check, mode, tmp, tmp, live))
        if install.returncode != 0:
            print("%s: install failed: %s" % (name, install.stderr), file=sys.stderr)
            return 1

        after = ssh("grep -c '%s' %s || true" % (MARKER, live)).stdout.strip()
        if not after.isdigit() or int(after) < 1:
            print("%s: post-install verify failed" % name, file=sys.stderr)
            return 1
        in_bak = ssh("grep -c '%s' %s || true" % (MARKER, bak)).stdout.strip()
        if not in_bak.isdigit() or int(in_bak) != 0:
            print("%s: the backup already carries the change - refusing" % name, file=sys.stderr)
            return 1

        print("%s: installed and verified" % name)

    # Retire the old pooled state file - kept aside, not deleted, in case anyone wants its history.
    retire = ssh(
        "test -f %s/session.json && mv %s/session.json %s/session.json.retired-pooled-2026-09-21 "
        "&& echo retired || echo not-present"
        % (LIVE_STATE_DIR, LIVE_STATE_DIR, LIVE_STATE_DIR))
    print("pooled session.json: %s" % retire.stdout.strip())

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
