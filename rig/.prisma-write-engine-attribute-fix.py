# -*- coding: utf-8 -*-
"""Stop a dead Prisma query-engine from turning into a full-process outage.

Deploy: this patches a file inside the gateway's own installed `litellm` package
(`/root/.local/share/uv/tools/litellm/lib/python3.12/site-packages/litellm/proxy/db/prisma_client.py`
on LXC 104 / 192.168.1.162), not anything this repo ships or mounts. It has to be scp'd to the
gateway and run there with `python3` - there is no local copy of that file to edit in place.

Measured live on LXC 104, 2026-09-14: `journalctl -u litellm.service` over a 126-minute window
(20:49:44-22:45:54) showed 8 full restarts, 6 of which sat unresponsive for the full 90s
`stop-sigterm` timeout before systemd SIGKILLed the process. Every one of those 8 crashes carries
the identical line:

    LiteLLM Proxy:ERROR: utils.py:5331 - Prisma DB reconnect failed (1 consecutive).
    reason=engine_process_death error='Prisma' object has no attribute '_Prisma__engine'

Root cause, read from the installed packages themselves (litellm 1.99.0, prisma-client-py 0.15.0):
`litellm/proxy/db/prisma_client.py`'s `_write_engine()` does

    prisma_client._Prisma__engine = engine

assuming the generated `Prisma` client stores its query engine under the name-mangled private
attribute `__engine`. It doesn't - `prisma/_base_client.py` in this installed version keeps it in
a slot called `_internal_engine`, exposed through a public `_engine` property that already has
both a getter AND a setter (`_engine.setter` -> `self._internal_engine = engine`). Since `Prisma`
uses `__slots__` (no `__dict__`), assigning to a name that isn't a declared slot raises exactly the
AttributeError seen in the logs - every single time the heavy-reconnect path tries to hand the
freshly-recreated engine back to the client, so the elaborate escalation/generation-token recovery
logic already built into 1.99.0 never gets a chance to run: it dies on this one line before it can
finish, and the proxy sits deaf until systemd's timeout forces a SIGKILL and full restart.

`_read_engine()` in the same file already goes through the public `prisma_client._engine` property
correctly - only the write side pokes the private name. The fix makes `_write_engine` symmetric
with `_read_engine`: use the public property setter that already exists in this installed prisma
version, instead of a private attribute name that no longer exists on it.

Proof this fixes the dominant failure mode (a spontaneous, isolated engine death, not one that
races with a concurrent service stop): after deploying this fix and restarting once to load it,
`kill -9` was sent directly to the running query-engine subprocess to reproduce
`engine_process_death` on demand. Result - zero outage:

    23:06:25 prisma-query-engine PID 105954 exited (waitpid thread); triggering reconnect.
    23:06:25 Attempting Prisma DB reconnect. reason=engine_process_death
    23:06:25 query-engine 393aa359c9ad4a4bb28630fb5613f9c281cde053   <- new engine, same PID 105878
    23:06:29 ... /health/readiness 200 OK                            <- and every 5-6s after, no gap

Same litellm PID survived throughout; no "Stopping litellm.service", no SIGKILL, no restart.

A separate, narrower race remains: a live `engine_process_death` that overlaps with a *deliberate*
`systemctl restart litellm` (e.g. from `litellm-reload`, called by model-guard/model-daily-cap/etc.)
can still hang the graceful stop for the full timeout - one such case was observed live at 23:00:43,
coincident with `model-daily-cap.timer` firing at 23:00:42. That shutdown-time race is a different,
deeper bug in how the reconnect watchdog interacts with uvicorn's shutdown, judged too risky to
chase further unattended on a live production gateway in this session. See
`.litellm-timeout-stop-shrink.py` for the systemd-level mitigation that shrinks its outage window
instead (90s -> 15s) without needing to fix it here.

Idempotent: does nothing if the file already reads `prisma_client._engine = engine`.
"""
import ast
import io
import os
import shutil

PATH = "/root/.local/share/uv/tools/litellm/lib/python3.12/site-packages/litellm/proxy/db/prisma_client.py"
BAK = PATH + ".bak-prisma-engine-reconnect"

OLD = "        prisma_client._Prisma__engine = engine"
NEW = "        prisma_client._engine = engine"

text = io.open(PATH, encoding="utf-8").read()

if NEW in text and OLD not in text:
    print("  already patched: _write_engine uses the public _engine property setter")
else:
    assert OLD in text, "expected _write_engine body not found - litellm's prisma_client.py may have changed"
    patched = text.replace(OLD, NEW, 1)

    # validate both the original and the patched source parse as Python before touching anything
    ast.parse(text)
    ast.parse(patched)

    mode = os.stat(PATH).st_mode
    if not os.path.exists(BAK):
        shutil.copyfile(PATH, BAK)

    tmp = PATH + ".tmp-prisma-engine-reconnect"
    io.open(tmp, "w", encoding="utf-8", newline="\n").write(patched)
    os.chmod(tmp, mode)
    os.replace(tmp, PATH)
    print("  patched _write_engine: _Prisma__engine (broken, no such slot) -> _engine (the property that already exists)")
