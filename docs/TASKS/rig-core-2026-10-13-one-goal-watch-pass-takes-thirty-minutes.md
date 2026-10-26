---
status: open
project: free-llm-studio
area: goal-watch
filed: 2026-10-13
severity: major
priority: P1
estimate_h: 1
triage: "Per-room goal-watch jobs shipped (5c77980f (archive: «goal-watch: each room's ending is its own job, the pass only starts…»), e4a99e65 (archive: «goal-watch: slots refill, one lock per room, reviewer slot reserved…»), cfaffcd7 (archive: «goal-watch: wake-ups mark a room due instead of starting a process…»); test_goal_watch_serves_each_room_as_its_own_job); pass p95 56 s measured 2026-10-17 (45ca4ee7 (archive: «goal-watch: the overlap check reads a project's branches in one…»)); 24 h p95 and install quiesce under 2 min not recorded (2026-10-18)"
---

# One goal-watch pass takes thirty minutes

## Measured (2026-10-12/13, CT 109)

- A `goal-watch.service` pass started 20:48 UTC and was still `activating` at 21:26. Install waits on `goal-watch-quiesce` hit their 900 s bound twice in a row.
- Later installs waited 11 to 15 minutes for one pass.
- The journal shows the pass walking the rooms one after another, and running each room's test run, hygiene, validate and lint inline (vicus suite ~35–70 s per run, kontrl ~50 s).

## Why it matters

- **Every room is served once per pass.** A verdict, a fix round or a merge question waits for the slowest room's gate runs ahead of it.
- **Installs stall.** Every rigcore install waits for the pass to finish (quiesce), so a fix reaches the live rig 15–30 minutes late, and the dispatcher stays paused for that long.

## Wanted

- **Parallel gate runs.** Gate runs (tests, validate, lint) run outside the pass loop: a bounded worker pool, or one job per room keyed by head. The pass only reads the results.
- **Seat limits.** The test runners' own seats (`sk-run` heavy semaphore, `E2E_SEATS`) remain the limit on parallelism.
- **A cheap pass.** A pass that has nothing new to measure costs seconds.

## Acceptance

- The pass duration (journal start to end) has a p95 under 2 minutes over 24 h, with the same number of gate runs.
- `goal-watch-quiesce` waits under 2 minutes at install.

## Audit 2026-10-26 (PARTLY)

Per-room goal-watch jobs shipped (5c77980f, e4a99e65, cfaffcd7). Measured 2026-10-26 on CT 109 over 24 h from the journal (319 passes): goal-watch.service start-to-finish p50 241.8 s, p95 242.4 s, max 249.3 s - about 4 minutes against the acceptance of under 2 minutes at p95 (it was 30 minutes when filed). The near-constant value says a fixed 240 s wait, not work; find what the pass waits on. goal-watch-quiesce at install is not measured.
