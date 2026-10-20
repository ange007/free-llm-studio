---
id: rig-merge-2026-10-18-the-auto-merge-pass-runs-out-of-its-budget
project: free-llm
source: operator-audit
severity: major
priority: P1
estimate_h: 1
depends_on: []
evidence:
  - "Bridge log on CT 109, 2026-10-18 00:13-00:21 UTC: `auto-merge: pass rows=75 evaluated=71 head_calls=24 condition_runs=1 acted=0 120.9s (budget hit)`, then 106 s, 108 s, and 121.4 s with evaluated=68 of 76 (budget hit again). Every pass takes 100-120 s for one condition run."
  - "75 rows are walked every pass, most of them rooms whose task is already merged or abandoned (the stale sweep ended 40 such rooms the same night); 24-27 branch-head reads per pass go through the canvas shell (about 1-4 s each, see rig-canvas-2026-10-15-every-bash-call-scans-all-bash-events)."
  - "A row past the budget is not looked at that pass, so a ready branch can wait several passes for no reason."
acceptance: "(1) Rows that cannot merge (merged, abandoned, parked, no branch, task in done/) are dropped before any head read, from data the records already hold. (2) Branch heads are read once per project per pass (one git call listing all task branches), not once per row. (3) A pass with the current row count finishes under 30 s with no budget hit, measured over a day of logs. (4) Due rows still go first."
generated_by: operator-audit
triage: "Items 1, 2 and 4 done by aafeeec1 (archive: «auto-merge pass: drop rows that cannot merge, read branch heads once…») (passfacts.py, bridge.py _automerge_facts, test_auto_merge_pass_reads_once_per_project). Missing: item 3, a day of live logs showing a pass under 30 s with no budget hit (2026-10-18)"
---

The auto-merge pass spends its whole 120 s budget walking rows that cannot merge, so ready branches wait.

## Closed 2026-10-19

Items 1, 2 and 4 on `installed` since aafeeec1 (archive: «auto-merge pass: drop rows that cannot merge, read branch heads once…») / 4785a80c (archive: «task: the auto-merge pass runs out of its budget») (2026-10-18 03:45; passfacts.py, tests/test_auto_merge_pass_reads_once_per_project.py). Item 3, measured from `docker logs --since 24h oh-telegram` on CT 109 (read 2026-10-19 12:50 UTC): 627 passes
with 51-55 rows, p50 10.7 s, p95 14.7 s, p99 18.1 s; two passes over 30 s, both while the canvas did not answer: 02:36 (75.3 s) and 08:50:07 (220 s, "budget hit", evaluated=0; the log shows `ConnectionError` and `ReadTimeout` on the canvas for the branch read
from 08:46 to 08:50). A pass that cannot read branches because its canvas is down is not what this task measured; if the 220 s hit comes back with the canvas up, reopen with that log.
