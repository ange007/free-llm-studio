---
id: rig-apphost-2026-09-23-a-demo-rebuilds-on-change-only-if-measured
project: free-llm
source: design decision
severity: minor
status: proposed
depends_on: []
evidence:
  - "A compose demo is rebuilt on every bring-up (`new-app`, `up`): measured 2026-09-23 on a throwaway
    pie-js tree, a line appended to packages/core/src/index.ts was served after `sk-run up
    pie-js-pv-skdemopr` (49 s; pie-core.js 72a5b815786d -> 7060c056344f, marker present); a syntax
    error then made `up` fail and pie-core.js stayed 7060c056344f."
  - "A file watcher (`rebuild: on-change`) was specified and deliberately not built: the owner asked
    for it only if a measured need appears."
  - "Known edge: if a project's compose.demo.yaml is edited into a form sk-demo.py refuses, `up` says
    so and leaves the running containers, but the stack's include still points at the new file, so a
    later `docker compose ps/logs` in the stack reads the refused file."
---

# A demo rebuilds when its files change - only if a need is measured

## What to do

Before building anything: count, over two weeks, how often an owner or a room calls `up`/`serve_for`
just to see a change (sk-run logs `heavy mode=-x` lines with `verb=up` for `-demo`/`-pv-` stacks). If
that is frequent, add an opt-in poll watcher per stack (debounced for MEGA's write bursts, one build
at a time, `up -d --build` so a failed build keeps the last good containers). Also consider snapshotting
the last accepted project file into the stack directory so the edge above cannot happen.

## Acceptance

- A measurement is recorded here first; the watcher exists only if it justifies it.

## Closed 2026-10-13 (triage): merged into rig-apphost-2026-09-28-a-merge-leaves-the-demo-stale-and-nobody-knows

Every requirement and acceptance item was carried to the target under `## Merged from rig-apphost-2026-09-23-a-demo-rebuilds-on-change-only-if-measured.md (2026-10-13)`.
