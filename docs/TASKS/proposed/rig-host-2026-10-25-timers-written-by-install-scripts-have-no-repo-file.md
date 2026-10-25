---
id: rig-host-2026-10-25-timers-written-by-install-scripts-have-no-repo-file
project: free-llm-studio
source: operator
severity: minor
depends_on: []
evidence:
  - "rig-gateway-watch.timer (stalled ~5 h on 2026-10-25) has no .timer file in the repo: its text lives inside rig/.install-gateway-watch.py; so do rig-carry-tools, rig-pvestatd-probe and similar. The OnActiveSec rule (f6c516f4) and its test only see repo .timer files, and rig-ship cannot install or drift-check them."
acceptance: "Every rig timer that runs on a host has a unit file in devtools-stacks/systemd (or the stack it belongs to) and a rig-ship row; the install scripts that wrote them are deleted or reduced to the rows; tests/test_every_timer_schedules_after_a_restart.py covers them; rig-ship's drift check sees no difference on the hosts."
generated_by: operator
proposed_on: 2026-10-25
priority: P2
estimate_h: 2
---

# Timers written by install scripts have no repo file

Some rig timers were installed by one-off scripts that carry the unit text inline. They escape the timer rule, its test and rig-ship's
drift check. Each one becomes a unit file with a row in the table.
