---
id: rig-model-2026-10-19-client-faults-name-the-window-they-count
project: free-llm-core
source: measurement
severity: minor
status: done
resolved_on: 2026-10-25
outcome: "core 10e33b1 / 5f9363c (pinned b0d1fbb1)"
depends_on: []
evidence:
  - "core/litellm/model-health:570-593: `client_faults.window` is the count of the last fast step that read ok (the widest of FAST_STEPS = 30, 120, 360 min), and `client_faults.day` is over SLOW_HOURS = 24. health.json states the first width nowhere: `windows.fast_minutes` is set at :657 to `window_used`, the widest window any ROUTE needed (a record's own `window_minutes`, :617), which is 30 on a quiet fleet while the client count covers 360."
  - "rig-overseer's digest (host-scripts/overseer_facts.py::fault_line) has to print '<n> in the fast window (its width is not in this health.json)' because of it; with the field it prints 'in the last 360 min'. Same gap as rig-overseer-2026-10-18-the-digest-states-four-facts-wrongly-and-the-pass-files-them-as-faults (fact 2)."
acceptance: "health.json carries `client_faults.window_minutes` equal to the step `client_fast` was read over; a test in free-llm-core asserts it for a run where the 360 step answered and for one where only the 30 step did. After a re-pin, the overseer digest line reads 'in the last 360 min'."
generated_by: claude
proposed_on: 2026-10-19
priority: P2
estimate_h: 0.5
triage: "new 2026-10-19: found while fixing the overseer digest; a core change - fix in free-llm-core first, then re-pin (docs/OPERATOR.md, the core/rig split)"
---

# The proxy's client-fault count does not say which window it counts

Write `window_minutes` next to `day` and `window` in `client_faults` (the minutes of the step whose result `client_fast`
holds, and `hours` for `day` is already `windows.slow_hours`). `rig-overseer` reads it when present and falls back to a
labelled "width not recorded" line when not, so the change can land in either order.

## Not done in the rig (2026-10-25)

`core/litellm/model-health` in the rig is the read-only pinned copy (`core.pin`, tests/test_core_pin.py): an edit here breaks the pin. The change is
core-side. In the core's `litellm/model-health` `main()`, the loop `for minutes in FAST_STEPS:` sets `client_fast = client` for each step that read ok;
keep the step beside it (`client_minutes = minutes`, initial 0) and write it at the `client_faults` dict (core `model-health:594`):
`"client_faults": {"day": ..., "window": ..., "window_minutes": client_minutes, ...}`. Test in the core for a run where the 360 step answered and
one where only the 30 step did; then `rig/core-pin origin/main` (it now runs the planner goldens first).
