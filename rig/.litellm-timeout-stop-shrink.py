# -*- coding: utf-8 -*-
"""Shrink the crash-loop outage window from ~90s to 15s when the Prisma reconnect hang recurs.

Deploy: writes a systemd drop-in on the gateway (LXC 104 / 192.168.1.162), not anything this repo
mounts locally. Scp to the gateway and run with `python3`, then `systemctl daemon-reload`.

Measured live on LXC 104, 2026-09-14: even after fixing the `_Prisma__engine` AttributeError in
litellm's own `db/prisma_client.py` (see `.prisma-write-engine-attribute-fix.py` - a real, verified
bug, and confirmed by a direct `kill -9` of the query-engine subprocess to give a clean, zero-outage
self-heal), a live `engine_process_death` that happened to coincide with a *deliberate*
`systemctl restart litellm` (triggered by `model-daily-cap.timer` -> `litellm-reload`, one second
earlier) still produced the identical 90s outage:

    23:00:43 Stopping litellm.service ...
    23:00:43 prisma-query-engine PID ... exited (waitpid thread); triggering reconnect.
    23:00:43 Attempting Prisma DB reconnect. reason=engine_process_death
    23:00:43 INFO: Shutting down / Waiting for connections to close.
    23:02:13 State 'stop-sigterm' timed out. Killing.   <- 90 seconds later

So the AttributeError was one real bug, fully fixed for the dominant case (a spontaneous, isolated
engine death), but not the only one: the reconnect watchdog can still race with a concurrent,
deliberate service stop closely enough to hang the whole graceful-shutdown window, regardless of
trigger. Tracking down and fixing that shutdown-time race inside litellm's own shutdown/reconnect
interaction is a bigger, riskier change than is safe to make unattended on a live production
gateway in this session.

The standing fallback for exactly this situation is a systemd-level mitigation: shrink
`TimeoutStopSec` so systemd's SIGKILL fires in 15s instead of the default 90s. This does not fix
the underlying race, but it cuts that occurrence's outage window by 6x - the same trade a normal
graceful stop already accepts today (a stuck stop always ends in a SIGKILL; this just makes that
arrive sooner).

Idempotent: writes only if the drop-in doesn't already contain this exact TimeoutStopSec.
"""
import io
import os

DROPIN_DIR = "/etc/systemd/system/litellm.service.d"
DROPIN_PATH = DROPIN_DIR + "/90-timeout-stop.conf"

CONTENT = (
    "# Installed by rig-model-2026-09-14-prisma-engine-death-crash-loops-the-gateway-every-2-3-minutes.\n"
    "# The Prisma-engine reconnect watchdog can hang the graceful stop indefinitely; do not make every\n"
    "# occurrence cost the full 90s default - SIGKILL after 15s instead.\n"
    "[Service]\n"
    "TimeoutStopSec=15\n"
)

if os.path.exists(DROPIN_PATH) and io.open(DROPIN_PATH, encoding="utf-8").read() == CONTENT:
    print("  already installed: TimeoutStopSec=15 drop-in present")
else:
    os.makedirs(DROPIN_DIR, exist_ok=True)
    if os.path.exists(DROPIN_PATH):
        io.open(DROPIN_PATH + ".bak-timeout-stop", "w", encoding="utf-8").write(
            io.open(DROPIN_PATH, encoding="utf-8").read()
        )
    tmp = DROPIN_PATH + ".tmp-timeout-stop"
    io.open(tmp, "w", encoding="utf-8", newline="\n").write(CONTENT)
    os.chmod(tmp, 0o644)
    os.replace(tmp, DROPIN_PATH)
    print("  installed %s: TimeoutStopSec=15 (was systemd default 90s)" % DROPIN_PATH)
