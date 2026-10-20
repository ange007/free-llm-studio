#!/usr/bin/env python3
"""Turn pilot 1 (trim) / pilot 2 (cache) on or off for one canvas conversation.

Run on devtools LXC 109 (piped over ssh, per `rig-change`: `ssh root@192.168.1.232 python3 - <args>`,
or `pct exec 109 -- python3 -` from the hypervisor if that route is the one that answers). Writes or
removes `/root/.openhands-canvas/hooks-state/pilot-<session_id>.json`, which `obs-cap-guard.py` and
`dedupe-reads.py` read fresh on every tool call — no restart, and a session_id with no marker is
completely unaffected, which is what makes "new rooms only, never a running one" possible without
touching `bridge.py` or `rig-autodispatch` (both out of bounds for this change - other agents own them).

`session_id` here is the canvas conversation id (dashed uuid) — the same value the panel calls `cid`,
visible in `/api/dash/rooms` and in the room's own worktree path
`.worktrees/<cid>/<project>`. It reaches the hook payload as-is (`event["session_id"]`).

Usage:
    python3 pilot-room-flag.py <session_id> on  [--trim] [--cache]   # default: both, if neither given
    python3 pilot-room-flag.py <session_id> off
    python3 pilot-room-flag.py --list
"""
import argparse
import json
import os
import sys

STATE_DIR = "/root/.openhands-canvas/hooks-state"


def marker_path(session_id):
    safe = session_id.replace("/", "_")[:64]
    return os.path.join(STATE_DIR, "pilot-%s.json" % safe)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session_id", nargs="?")
    parser.add_argument("state", nargs="?", choices=("on", "off"))
    parser.add_argument("--trim", action="store_true", help="pilot 1: obs-cap-guard")
    parser.add_argument("--cache", action="store_true", help="pilot 2: dedupe-reads short message")
    parser.add_argument("--list", action="store_true", help="show every conversation with a flag set")
    args = parser.parse_args()

    if args.list:
        if not os.path.isdir(STATE_DIR):
            print("(no hooks-state directory yet)")
            return 0
        found = False
        for name in sorted(os.listdir(STATE_DIR)):
            if not (name.startswith("pilot-") and name.endswith(".json")):
                continue
            path = os.path.join(STATE_DIR, name)
            try:
                with open(path, encoding="utf-8") as fh:
                    flags = json.load(fh)
            except (OSError, ValueError):
                continue
            print("%s: %s" % (name[len("pilot-"):-len(".json")], flags))
            found = True
        if not found:
            print("(no conversation has a pilot flag set)")
        return 0

    if not args.session_id or not args.state:
        parser.print_help()
        return 1

    path = marker_path(args.session_id)
    if args.state == "off":
        if os.path.isfile(path):
            os.remove(path)
            print("removed %s" % path)
        else:
            print("nothing to remove (%s was not set)" % path)
        return 0

    trim = args.trim or not args.cache      # default: both on when neither flag given
    cache = args.cache or not args.trim
    flags = {"trim": bool(trim), "cache": bool(cache)}
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(flags, fh)
    print("wrote %s: %s" % (path, flags))
    return 0


if __name__ == "__main__":
    sys.exit(main())
