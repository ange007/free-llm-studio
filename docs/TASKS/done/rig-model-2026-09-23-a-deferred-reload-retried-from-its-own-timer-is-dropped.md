---
id: rig-model-2026-09-23-a-deferred-reload-retried-from-its-own-timer-is-dropped
project: free-llm
source: measurement
severity: medium
depends_on: []
evidence:
  - "`model-plan --apply --write` on 2026-09-23 wrote /etc/litellm/config.yaml at 00:39:48 and printed
    `Proxy restart: ok`. At 00:40:47 the callback `litellm-reload-pending.service` said `3 request(s) in
    flight - deferring the restart 30s, at most 150s (model-plan)`, then `Deactivated successfully`, and
    no timer was left. The proxy started at 00:31:38 was still serving at 00:42 - the new config was not
    live until a manual `litellm-reload --why ...` at 00:42."
  - "The same thing happened after the writes at 02:39:05 and 03:00:59: one `deferring` line from inside
    the pending unit, no new timer, the proxy unchanged until a manual call."
  - "Cause, in `litellm-reload::schedule()`: without `--force` it returns True (`already scheduled by an
    earlier caller`) if `litellm-reload-pending.timer` or `litellm-reload-pending.service` is active. When
    the deferral is decided inside the callback itself, the service that is active is the caller, so the
    retry is never created. `deferred_since` stays set, so the next unrelated caller after 150 s applies
    it - which is how it eventually happens, whenever model-guard or a person next calls it."
acceptance: "A deferral decided inside `litellm-reload-pending.service` schedules a new timer (e.g. skip
  the `is-active` check of UNIT when `INVOCATION_ID`/the own unit name says we are that unit). Proven by
  a `model-plan --apply --write` with requests in flight: the journal shows the deferral, then a later
  `restarted and ready` with no manual call, and `systemctl show litellm -p ActiveEnterTimestamp` moves."
generated_by: measurement
proposed_on: 2026-09-23
---

# A deferred reload retried from its own timer is dropped

`litellm-reload` defers a restart while requests are in flight and asks systemd to call it back in 30 s.
When that callback also finds requests in flight, it tries to schedule the next one - and `schedule()`
sees `litellm-reload-pending.service` active (itself) and concludes someone already scheduled it. So
the second deferral is the last one: the config on disk is new, the proxy is old, and nothing will
restart it until an unrelated caller shows up. Three times on 2026-09-23 after `model-plan --apply
--write`.

## Closed 2026-10-11

Fixed by 6cf377ba (archive: «fix: the gateway leaks memory and a deferred reload never fires») (same bug as done/rig-model-2026-09-29-the-gateway-leaks-memory-and-a-deferred-reload-never-fires): running_as_pending() reads /proc/self/cgroup so a pending run never stops its own unit and waits out the remaining budget in-process; tests/test_litellm_reload_a_deferred_reload_cancels_itself.py. Live: litellm-reload-pending.service runs show up as 'restarted and ready' lines in litellm-reload-why on 104.
