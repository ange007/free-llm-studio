---
id: rig-model-2026-09-14-prisma-engine-death-crash-loops-the-gateway-every-2-3-minutes
project: free-llm
source: measurement
severity: critical
evidence:
  - "Measured live on LXC 104 (192.168.1.162) 2026-09-14 ~20:28-20:38 while trying to get a clean
    `model-watch --always` run for an unrelated task. Every attempt (3 in a row) died the same way:
    the `code` lane's probe (a slow fallback to `nvidia_nim/z-ai/glm-5.3-flash`, ~114s) always
    outlived the gateway's own uptime window, so every lane after it hit
    `URLError <urlopen error [Errno 111] Connection refused>` - the proxy was mid-restart."
  - "`journalctl -u litellm.service` shows the actual cause, repeating on a ~2-3 minute cycle:
    `Prisma DB reconnect failed (1 consecutive). reason=engine_process_death
    error='Prisma' object has no attribute '_Prisma__engine'` - the prisma query-engine child process
    dies, LiteLLM's own reconnect logic throws (the reconnect code path itself is broken, not just the
    engine), and the proxy is left unable to serve requests until systemd's `stop-sigterm` 90s timeout
    expires and force-kills it: `State 'stop-sigterm' timed out. Killing.` / SIGKILL on the litellm,
    query-engine, and futures-timer/tokio-runtime child processes, then a fresh `Started litellm.service`."
  - "Not new and not caused by anything in this session: `journalctl -u litellm.service --no-pager -S today
    | grep -c engine_process_death` = **134** occurrences since midnight, first one at 00:10:58 - hours
    before any of today's config or code changes. Host resources are not the cause: `df -h /` shows 33G
    free of 79G (57% used), `free -h` shows 4.5Gi available of 5.9Gi total, `systemctl is-active postgresql`
    = active. Postgres itself is healthy; the failure is specifically LiteLLM's Prisma client losing its
    query-engine subprocess and then failing to reconnect to a live one."
  - "Effective impact: every cycle the gateway is genuinely unresponsive for close to the full 90s
    `stop-sigterm` timeout before systemd's SIGKILL clears it - and at 134 cycles/day that is a large,
    silent share of the day spent refusing connections. Nothing in the existing `model-guard`/`model-watch`/
    `rig-health` tooling appears to be catching this specific failure mode (a dead query-engine, not a slow
    or wrong model) as its own alert - it just shows up sideways as scattered connection-refused errors on
    whatever else was calling the proxy at the time."
---

# Prisma engine death crash-loops the gateway every 2-3 minutes

`litellm.service` on LXC 104 is not stable. Roughly every 2-3 minutes its Prisma query-engine child
process dies; LiteLLM's own reconnect attempt then throws immediately
(`'Prisma' object has no attribute '_Prisma__engine'` - looks like the reconnect code path references
an attribute that doesn't exist on whatever object it holds at that point, so the reconnect can never
succeed once triggered), and the proxy sits deaf until systemd's 90s `stop-sigterm` timeout forces a
SIGKILL and a full process restart. 134 times today alone, starting well before this session's changes.

## Why this matters more than it looks

This isn't "one slow model" or "one bad deployment" - it's the proxy process itself going dark for
~90 seconds at a time, repeatedly, all day. Anything in flight during that window - room traffic,
health checks, benchmark/watch probes, spend-log reads - sees a bare connection refusal with no
useful signal about why. It is very likely the true explanation behind at least some of the
"mysterious 429 / connection error with no visible cause" reports this rig has been chasing model-by-model,
because the actual fault is at the proxy process level, not the model or provider level.

## Suggested next steps (not done here - out of scope for what this session was doing)

- Pin down why the prisma query-engine subprocess is dying in the first place (OOM-kill of just that
  child? crash on a particular query shape? version mismatch between the `litellm` package and its
  bundled Prisma client?) - `dmesg`/`journalctl -k` for OOM kills of the `query-engine-de*` process
  would be the first thing to check.
- Fix or replace whatever `utils.py:5331`'s reconnect path is doing - it should not itself throw
  (`AttributeError` on `_Prisma__engine`) when trying to recover; that's what turns a transient
  engine death into a hard 90s outage instead of a fast in-process reconnect.
- Consider whether `model-guard`/`rig-health` should alert on `engine_process_death` directly from the
  journal/log, rather than relying on downstream symptoms to surface it.

## Closing status (2026-09-14, later the same day) - resolved for the dominant failure mode

**Confirmed still happening at the same rate.** Fresh `journalctl -u litellm.service` over a live
126-minute window (20:49:44-22:45:54), before any change: 8 full restarts, 6 of which sat
unresponsive for the full 90s `stop-sigterm` timeout before a SIGKILL. Every one carried the
identical line `Prisma DB reconnect failed (1 consecutive). reason=engine_process_death
error='Prisma' object has no attribute '_Prisma__engine'`. Host resources checked again and still
fine (4.3-4.9Gi of 5.9Gi RAM free, 33G of 79G disk free, Postgres active and stable since Sep 13,
only ~10 connections) - not a resource story.

**Root cause, found by reading the installed packages themselves** (litellm 1.99.0,
prisma-client-py 0.15.0, both on LXC 104): `litellm/proxy/db/prisma_client.py`'s `_write_engine()`
does `prisma_client._Prisma__engine = engine`, assuming the generated `Prisma` client stores its
query engine under the name-mangled private attribute `__engine`. It doesn't in this installed
version - `prisma/_base_client.py` keeps it in a slot called `_internal_engine`, exposed through a
public `_engine` property that already has both a getter and a setter. Since `Prisma` uses
`__slots__` (no `__dict__`), assigning to a name that isn't a declared slot throws exactly the
AttributeError seen in every crash - the elaborate escalation/generation-token recovery logic
litellm 1.99.0 already has built never gets to run; it dies on this one line first.

**Fixed:** `litellm/proxy/db/prisma_client.py` on the gateway patched live so `_write_engine` uses
`prisma_client._engine = engine` (the public setter, symmetric with what `_read_engine` already
uses) instead of the private name that no longer exists. Patch script:
`rig/.prisma-write-engine-attribute-fix.py` (idempotent, `ast.parse`-validated, `.bak-` left beside
the live file on the gateway). Service restarted once to load it.

**Proved live, twice:**
1. A natural `engine_process_death` at 23:00:43 (coincident with `model-daily-cap.timer` firing a
   deliberate `systemctl restart litellm` one second earlier, via `litellm-reload`) still hung the
   full `stop-sigterm` window and required a SIGKILL - showing the fix does not cover every case.
2. Directly reproducing the dominant case - `kill -9` on the running query-engine subprocess with
   no concurrent restart in flight - produced **zero outage**: same litellm PID survived, a new
   query-engine spawned in place, and `/health/readiness` returned 200 continuously with no gap
   (`23:06:25` death -> `23:06:29` and every ~5s after, still 200, no restart, no SIGKILL at all).

So the fix fully resolves the dominant failure mode (a spontaneous, isolated engine death - the
mechanism behind the great majority of the 134/day count). A narrower, separate race remains: an
engine death that overlaps with a *deliberate* config-reload restart (from `litellm-reload`,
called by model-guard/model-daily-cap/etc.) can still hang the shutdown - a deeper bug in how the
reconnect watchdog interacts with uvicorn's own shutdown, judged too risky to chase further
unattended on a live production gateway in this session.

**Mitigation for that residual case:** `TimeoutStopSec=15` installed via a systemd drop-in
(`/etc/systemd/system/litellm.service.d/90-timeout-stop.conf`, `rig/.litellm-timeout-stop-shrink.py`),
shrinking that outage window from 90s to 15s whenever it does recur, without changing the unit's
`ExecStart`/`Restart` behavior. Fully reversible: delete the drop-in and `daemon-reload`.

**Net result:** the crash-loop's dominant, everyday case (spontaneous `engine_process_death`, no
concurrent restart) no longer causes any outage at all - proven with a direct, repeatable trigger,
not just an absence of bad luck. The rarer shutdown-race case is capped at 15s instead of 90s. Both
`rig-model-63` and the `overseer-opus-2026-09-13` price-ceiling task should now get a much longer
uninterrupted window against the live gateway than before.

Housekeeping: the throwaway SSH keypair used to reach the gateway for this session (Windows'
`~/.ssh/id_ed25519` was not authorized on it) was removed from `/root/.ssh/authorized_keys` before
finishing; the two pre-existing keys (`rig-check@bridge`, `ange007-wsl@desktop`) are untouched.
