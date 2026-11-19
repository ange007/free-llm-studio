---
id: rig-panel-2026-11-11-dash-and-projects-wait-on-two-cold-apis
project: free-llm
status: proposed
source: measurement
severity: moderate
priority: P2
estimate_h: 3
generated_by: operator
proposed_on: 2026-11-11
evidence:
  - "CT 109 2026-11-11 ~03:40 UTC: curl /api/dash/throughput 62.6 s, 59.5 s, 37.1 s back to back; /api/dash/proposed 15.6 s cold, 0.22 s while cached"
  - "rig/slot-test --panel-smoke after ship bdee77d0 (2026-11-11): 3 findings, /dash twice and /projects, each 'Page.goto: Timeout 20000ms exceeded ... networkidle'; 2026-11-10 (slots st, gov1110): the same /dash finding twice"
  - "rigcore/panel/throughput.py:508 cached('dash_throughput', 30, produce): every 30 s a page waits for git logs and journals of every project; CPU pressure some avg10 14.6 on CT 109 at the time"
acceptance: "rig/slot-test <slot> --panel-smoke after a panel restart reports no 'failed to load' for /dash or /projects, and a cold curl of /api/dash/throughput and /api/dash/proposed answers in under 2 s"
check: "rig/slot-test <slot> --panel-smoke"
files: devtools-stacks/rig-core/rigcore/panel/throughput.py, devtools-stacks/rig-core/rigcore/panel/proposed.py
---

# The dash and projects pages wait on two cold APIs, so the panel smoke cannot load them

The post-ship panel smoke fails to load /dash (2026-11-10 and 2026-11-11) and /projects (2026-11-11). Playwright waits for networkidle for 20 s, and two
APIs take longer than that on a cold cache: `/api/dash/throughput` (git logs and journals, cached 30 s) and `/api/dash/proposed` (every project's drafts,
cached 20 s). A smoke that always fails on a slow page teaches everyone to ignore it.

What changes: both answers are built in the background, or the last answer is kept and served stale while one refresh runs (as `/api/now` already
does since 2026-11-10), so a page never waits for a cold build.

Out of scope: what either table shows.
