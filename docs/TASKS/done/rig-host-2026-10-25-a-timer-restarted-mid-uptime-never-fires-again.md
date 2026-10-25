---
id: rig-host-2026-10-25-a-timer-restarted-mid-uptime-never-fires-again
project: free-llm
source: operator
severity: major
status: done
resolved_on: 2026-10-25
outcome: "38 repo timers gained OnActiveSec = their OnBootSec (every one with OnUnitActiveSec outside the pinned core/; goal-watch already had one); the 10 timers under core/ are owed the line in the free-llm-core repo (core/ is never edited here, tests/test_core_pin.py) and are listed in the test as a shrinking ratchet. rig-failed-units sweep names an enabled active timer with no next elapse in the same notice as a failed unit (stalled_timers, every host that runs the sweep); rig-layout unquiesce checks each timer it started and starts the service of one with no next elapse, journaled. Tests: test_every_timer_schedules_after_a_restart, test_rig_failed_units, test_rig_layout_2026_10_25. Not shipped. Gap: rig-gateway-watch.timer (and the other installer-written timers) have no repo file, so only the sweep and unquiesce cover them."
depends_on: []
evidence:
  - "2026-10-25: the projects-root rename window ran `rig/rig-layout quiesce` (stopped + masked the rig timers) and `unquiesce` (unmasked and started them). Afterwards three timers sat at SubState=elapsed with no next elapse and never fired again: rig-gateway-watch.timer on serv1 (the gateway watchdog, silent about 5 h), rig-hv-pull.timer on serv1 (last run 16:39), mega-revert-watch.timer on VM 105."
  - "All three have OnBootSec= plus OnUnitActiveSec= only (devtools-stacks/systemd/rig-hv-pull.timer: OnBootSec=5min, OnUnitActiveSec=30min). systemd.timer(5), read on CT 109: OnActiveSec is relative to the timer's own activation; OnUnitActiveSec is relative to when the service was last activated; the page says an OnBootSec point already in the past elapses at once on activation and that this is not so for the other directives, yet the measured timers did not run after the restart (they had already fired their boot point in this boot). A timer started mid-uptime whose service has no activation to count from schedules nothing; OnActiveSec is the one base a restart always provides."
  - "The operator started each service once by hand and the timers then rescheduled. Nobody noticed for 5 hours: rig-failed-units sweeps only failed units (`systemctl --failed`), and an elapsed timer is not failed."
acceptance: "Every timer unit in the repo (`git ls-files '*.timer'`; the pinned core/ ones through the core repo, listed in the test) with OnUnitActiveSec= or OnUnitInactiveSec= also has OnActiveSec= no later than its OnBootSec (or 1min), the existing lines kept; a test holds it for every timer. rig-failed-units sweep reports an enabled, active timer with no next elapse in the notice it already sends for a failed unit, on every host it covers, once per incident; a test holds it. rig/rig-layout unquiesce checks that each timer it started has a next elapse and starts the service of one that has none, as a journaled step; a test holds it. docs/OPERATOR.md carries the rule."
generated_by: operator
proposed_on: 2026-10-25
priority: P1
estimate_h: 2
---

# A timer restarted mid-uptime never fires again

`OnBootSec=` plus `OnUnitActiveSec=` is a timer that works from boot and breaks on a restart. The boot point is behind it, and the unit
it activates has not run since, so `OnUnitActiveSec` has nothing to count from. The timer sits at `SubState=elapsed` with no next elapse.
It is still `active`, still `enabled`, not failed, so nothing reports it.

Three layers close it:

1. Every timer that counts from its own service also counts from its own start (`OnActiveSec=`), so any `systemctl start x.timer` schedules
   the next run. The value is the timer's `OnBootSec` (the delay it already has for a first run), `1min` when there is none.
2. `rig-failed-units sweep` (the one existing check, on 109, 104, 105 and serv1) also lists enabled, active timers with no next elapse
   and no run of their service in progress, with a unit-relative trigger. One notice names failed units and stalled timers together, once
   per incident, with the repair (`systemctl start <its .service>`).
3. `rig/rig-layout unquiesce` rechecks each timer it started and starts the service of one with no next elapse, as a journaled step. A
   timer still without one afterwards is said, and never turns the exit code (the driver would stop before the next host).

Owed by the core: the ten timers under `core/` (model-guard, model-health, model-repair, model-refusals, model-daily-cap, quota-watch,
ollama-watchdog, quota-replan, litellm-reload-recheck, last-chance-scrub) are the pinned copy of the free-llm-core repo. They get the same
line there and arrive with the next `rig/core-pin`. Until then layers 2 and 3 cover them (the sweep runs on LXC 104).

Not covered by a file: `rig-gateway-watch.timer`, `rig-carry-tools.timer`, `rig-pvestatd-probe.timer` and the other timers an installer
script wrote (`rig/.install-*.py`) have no `*.timer` file in the repo. Layers 2 and 3 cover them; layer 1 reaches them only when each gets
a repo file and a rig-ship row.
