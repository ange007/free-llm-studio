---
id: rig-model-2026-10-19-client-faults-name-the-window-they-count
project: free-llm-core
source: measurement
severity: minor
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
