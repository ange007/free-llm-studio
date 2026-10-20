#!/usr/bin/env python3
"""What the panel host holds after the settings work, and what it held before.

The bridge's `.env` is the file the operator cannot afford to have damaged: it is running and reads
thirteen other keys out of it. `env_set` refuses a write that would drop any key it found, and this
prints the evidence - the key list before the panel first touched the file (`.env.bak-panel`) against
the key list now - alongside the settings file, the messenger's resolved destination and the
actions.log lines the whole session left. No value is printed for any key whose name says secret.
"""
import io
import json
import os
import re
import sys
import urllib.request

ENV = "/opt/stacks/oh-telegram/.env"
BAK = ENV + ".bak-panel"
SETTINGS = "/var/lib/review-server/settings.json"
ACTION_LOG = "/var/lib/review-server/actions.log"
SECRETISH = re.compile(r"TOKEN|KEY|SECRET|PASS", re.I)


def keys_of(path):
    found = []
    try:
        for line in io.open(path, encoding="utf-8"):
            if "=" in line and not line.strip().startswith("#"):
                found.append(line.split("=", 1)[0].strip())
    except OSError as error:
        return [], str(error)
    return found, ""


def main():
    print("=== the bridge env, by key name and value length only ===")
    was, why = keys_of(BAK)
    now, _ = keys_of(ENV)
    print("  %s : %d keys%s" % (BAK, len(was), (" (" + why + ")") if why else ""))
    print("  %s : %d keys" % (ENV, len(now)))
    print("  keys the panel would have dropped: %s" % (sorted(set(was) - set(now)) or "none"))
    print("  keys the panel added: %s" % (sorted(set(now) - set(was)) or "none"))
    print("  mode: %s" % oct(os.stat(ENV).st_mode & 0o777))
    for line in io.open(ENV, encoding="utf-8"):
        if "=" not in line or line.strip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if SECRETISH.search(key):
            print("    %-24s = <%d characters>" % (key, len(value)))
        else:
            print("    %-24s = %r" % (key, value))

    print()
    print("=== %s ===" % SETTINGS)
    print(io.open(SETTINGS, encoding="utf-8").read().rstrip())

    print()
    print("=== where a notice goes now, as the notifier resolves it ===")
    with urllib.request.urlopen("http://127.0.0.1:8099/api/dash/messenger", timeout=60) as answer:
        said = json.load(answer)
    print("  platform=%s  goes_to=%s  pinned=%s  token=%s (%d chars)  events=%s"
          % (said["platform"], said["goes_to"], said["pinned"],
             "present" if said["token_present"] else "absent", said["token_len"], said["events"]))

    print()
    print("=== actions.log: every write this session made ===")
    lines = [line.rstrip("\n") for line in io.open(ACTION_LOG, encoding="utf-8")
             if line.startswith("2026-09-09 21:2") or line.startswith("2026-09-09 21:3")]
    for line in lines:
        print("  " + line)
    print("  %d lines" % len(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
