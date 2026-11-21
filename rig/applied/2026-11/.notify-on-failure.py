# -*- coding: utf-8 -*-
"""Every gateway unit tells a human when it fails, instead of failing into the journal.

Measured: `model-daily-cap` crashed nine times over four hours and nobody knew - the timer reported
success to nothing in particular and the traceback went to the journal. The same is true of every other
guard, and of `litellm.service` itself.

systemd already has the hook for this. `OnFailure=` fires a unit when the first one fails, `%n` passes the
failed unit's name, and a template unit takes it from there: `rig-notify@.service` reads the last few
journal lines of whatever failed and sends them through the one channel that now works.

The drop-in is a separate file under `<unit>.d/`, so a package update or a rewrite of the unit itself does
not remove it, and `systemctl cat` shows exactly where it came from.
"""
import io
import os
import subprocess

TEMPLATE = "/etc/systemd/system/rig-notify@.service"
# Superseded 2026-09-23 by rig/.a-prisma-engine-is-photographed-while-it-grows.py: the template now runs
# `rig-unit-failed %i` (Result named - oom-kill included -, counted, access lines dropped, keys redacted).
# Its canonical text is devtools-stacks/litellm/rig-notify@.service; a re-run of this script must not
# put the old inline `sh -c` back, so it writes that file when it is present beside the repo.
_CANON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "devtools-stacks", "litellm",
                      "rig-notify@.service")
UNIT_BODY = io.open(_CANON, encoding="utf-8").read() if os.path.exists(_CANON) else """[Unit]
Description=Tell a human that %i failed
# Written by rig; the channel is `rig-notify`, whose own self-test proves it can reach a chat.

[Service]
Type=oneshot
ExecStart=/usr/local/bin/rig-unit-failed %i
"""

DROPIN = """[Unit]
# A silent failure is not a failure anybody acts on. See rig-notify@.service.
OnFailure=rig-notify@%n.service
"""


def units():
    """Our own units: the proxy and every guard timer's service, taken from systemd rather than a list."""
    out = subprocess.run(["systemctl", "list-unit-files", "--no-legend", "--type=service"],
                         capture_output=True, text=True).stdout
    found = []
    for line in out.split("\n"):
        name = line.split()[0] if line.split() else ""
        if not name.endswith(".service"):
            continue
        if name.startswith("rig-notify@"):
            continue
        if name.startswith(("litellm", "model-", "provider-", "llm-")):
            found.append(name)
    return sorted(found)


io.open(TEMPLATE, "w", encoding="utf-8", newline="\n").write(UNIT_BODY)
print("  wrote %s" % TEMPLATE)

added = []
for unit in units():
    folder = "/etc/systemd/system/%s.d" % unit
    os.makedirs(folder, exist_ok=True)
    path = folder + "/50-notify-on-failure.conf"
    if not os.path.exists(path):
        io.open(path, "w", encoding="utf-8", newline="\n").write(DROPIN)
        added.append(unit)
subprocess.run(["systemctl", "daemon-reload"], check=False)
print("  OnFailure added to %d unit(s): %s" % (len(added), ", ".join(u[:-8] for u in added) or "none"))
print("  (%d of our units in total)" % len(units()))
