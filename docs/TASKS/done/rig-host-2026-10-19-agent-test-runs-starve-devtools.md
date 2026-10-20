---
id: rig-host-2026-10-19-agent-test-runs-starve-devtools
project: free-llm
source: operator-audit
severity: major
priority: P1
estimate_h: 1.5
depends_on: []
evidence:
  - "2026-10-19 00:11 UTC, serv1: CT 109 at 11.9 of 12 GB plus 1.1 GB swap, /sys/fs/cgroup/lxc/109/memory.pressure full avg300 65.8, 63 processes in
    D state, load 138. Two `/root/suite.sh` full suites (pytest -n 3) had run 48 minutes instead of ~4, and several agents' narrow runs
    (`uv run ... pytest -n 3 <files>`, outside the suite seats) ran beside them; six agents looked stalled for over an hour."
  - "Killing the 8 pytest processes took 109 from 11.9 GB to 4.6 GB in 20 s and pressure to ~2%. The bridge, canvas and two rooms were running
    throughout. Same failure shape as 2026-10-07 (memory: no-local-test-runs)."
  - "Runtime fix applied by hand on serv1: /sys/fs/cgroup/lxc/109/ns/.lxc (where every `pct exec` process lands) memory.high=4.5G, memory.max=5G,
    memory.swap.max=512M. Lost when CT 109 restarts."
acceptance: "(1) The cap on the pct-exec cgroup of CT 109 is applied by a unit on serv1 at CT start and re-checked periodically (a value read from
  rig.conf, not hard-coded), with a notice when it had to be re-applied. (2) Every pytest run on 109 - narrow or full - goes through one wrapper
  that takes a seat (the same two flock seats as /root/suite.sh, or rig-test-env run) and runs in a scope with its own MemoryMax and a timeout;
  /root/suite.sh uses it. (3) The agent-brief template in docs/OPERATOR.md names the wrapper instead of bare `uv run pytest`. (4) A test for the
  wrapper's command shape and the cap script."
triage: "Branch fix/test-cap-persistent (2026-10-19): (1) rig-test-cap + rig-test-cap.timer on serv1 (rig-ship rows, values from rig.conf, notice on re-apply), (2) was done by rig/slot-test + pt.py, the legacy runners (/root/suite.sh, pt-legacy.sh, ~15 /root/*.sh) are retired by rig/pt-install.sh, (3) docs/OPERATOR.md brief sentence, (4) tests/test_rig_test_cap.py. Open until the operator ships it, enables the timer and runs pt-install.sh"
generated_by: operator-audit
proposed_on: 2026-10-19
---

# Agent test runs starve devtools

Two seats limit the full suites, but nothing limits the narrow runs agents start beside them. Six agents at once took CT 109 to its memory limit,
and every test, the bridge and the canvas crawled for an hour.

## Closed 2026-10-19

On `installed` (ed0e7ea2 (archive: «rig-test-cap: the memory cap on CT 109's pct-exec cgroup is applied…») rig-test-cap + merge 521effd5 (archive: «Merge branch 'fix/test-cap-persistent' into ship/cap»), 2026-10-19). Live, read-only 2026-10-19 12:40 UTC: on serv1 `rig-test-cap.timer` is enabled and active and its last run logged "CT 109 cap in place (memory.high 4.5G,
memory.swap.max 512M, memory.max 5G)"; `/sys/fs/cgroup/lxc/109/ns/.lxc/memory.high` reads 4831838208 and `memory.max` 5368709120. On CT 109 `/root/suite.sh` and `/root/pt-legacy.sh` are 4-line stubs that refuse
("every test run goes through /root/pt.py"), and `/root/pt.py` has the md5 of rig/pt.py (e833b82e). Acceptance 1 = rig-test-cap (devtools-stacks/host-scripts/rig-test-cap, systemd unit and timer, rig-ship rows);
2 = rig/slot-test + pt.py with the retired legacy runners (rig/pt-install.sh ran); 3 = docs/OPERATOR.md "Test runs for agents: rig/slot-test"; 4 = tests/test_rig_test_cap.py. The re-apply notice after a CT 109 restart
has not been exercised live (no restart since).
