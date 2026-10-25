---
id: rig-tests-2026-10-19-tier-3-takes-ten-minutes-on-one-worker
project: free-llm-studio
source: operator
severity: minor
priority: P3
estimate_h: 2
depends_on: []
evidence:
  - "2026-10-19, `rig/slot-test t3 --tier3` on CT 109: 258 passed, 1 skipped in 624 s on one worker (one Chromium); the full suite without it is 347 s. So `--full` does not run tier 3 and says so (`TIER3_NOTE`), and a panel ship needs a separate 10-minute run."
acceptance: "(1) Measure `-n 2` for tier 3 inside the 4.5G/5G test cap (peak of the whole cgroup, not a worker's RSS: each worker owns a Chromium). (2) If two fit with headroom, tier 3 runs with two; if the whole of it then takes under 4 minutes, `--full` runs it after the suite and the NOT RUN line goes. (3) Otherwise `--tier3` picks the test files that name a changed panel file (the static rule of `--affected`)."
generated_by: operator
proposed_on: 2026-10-19
---

# Tier 3 is ten minutes on one worker

One worker was the brief's bound (one browser inside the test cap). It makes a whole tier 3 nearly twice a full suite, so it stays out of `--full`.
