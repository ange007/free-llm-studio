# Triage of docs/TASKS/proposed (2026-10-25)

Every proposal was checked against the code at installed 4fa5fd90 and free-llm-core f5c2d30, read-only (no runs). 210 files:
DONE 37, OBSOLETE 4, DUPLICATE 1, OPEN 168 (32 of them "unverified": the proof needs a live host or a run).

Applied the same day:
- 33 DONE moved to `done/` (incl. rig-dispatch-2026-10-21 after 82734657; its edit-without-test nudge is its own proposal now);
- 5 stale copies of tasks already in `done/` removed from `proposed/`;
- 4 OBSOLETE and 1 DUPLICATE moved to `rejected/` (overseer digest drafts of 09-19/20, lane rows rpm -> core quota_gate; the fresh-gateway
  callbacks one duplicates rig-core-2026-09-23-a-fresh-gateway-is-missing-half-of-what-the-live-one-runs).

## Shortlist (OPEN, by impact)

Order: rooms produce merged work; the free-model core; install safety; panel usability.

| # | id | problem | est h |
|---|---|---|---|
| 1 | rig-review-2026-10-24-a-superseded-record-keeps-a-reviewer-that-blocks-the-merge | old record's second review blocks an approved merge (`working`) | 2 |
| 2 | rig-gate-2026-10-24-the-gate-charges-a-stale-base-to-the-branch | e2e gate judges the branch on its old base | 4 |
| 3 | rig-apphost-2026-10-24-a-room-tree-borrows-a-node-modules-built-for-another-path | `slotenv.nm_cache_put` publishes absolute links into /work: "65 files failed to load" | 3 |
| 4 | rig-merge-2026-10-24-a-reconcile-round-asks-a-merge-the-room-may-not-make | fixround tells a room to merge the base; the hook refuses `git merge` | 4 |
| 5 | rig-review-2026-10-24-a-first-review-on-the-authors-model-counts-as-strong | an author can approve its own work | 1 |
| 6 | rig-supervise-2026-10-24-a-room-that-edits-without-testing-is-nudged-at-the-merged-rooms-rank | edit-without-test nudge (data: merged p90 43, failed p90 252) | - |
| 7 | rig-bridge-2026-10-21-a-cut-stage-is-briefed-with-findings-against-its-old-scope | old-scope findings contradict a narrowed stage | 2 |
| 8 | rig-dispatch-2026-10-14-a-library-task-asks-for-app-e2e-its-room-cannot-run | library acceptance names an e2e the room has no tool for | - |
| 9 | rig-dispatch-2026-10-23-the-queue-already-holds-tasks-the-readiness-check-would-refuse | eligibility never asks `taskready` | 4 |
| 10 | core-planner-2026-10-24-a-lane-head-that-fails-every-room-call-stays-head | head step-down needs >=5 calls; 2 failed review calls stay head | 3 |
| 11 | rig-model-2026-10-21-a-lane-that-times-out-moves-to-its-next-link | residual: context-window no-retry, tool-call-text per model | 3 |
| 12 | rig-model-2026-09-22-discovery-calls-groqs-free-models-paid-and-provider-apply-writes-that | panel "add Groq" replaces a working basket | 2 |
| 13 | rig-model-2026-10-22-unstamped-gateway-rows-read-as-money | ~1/3 deployments without `price_class` read as paid | 2 |
| 14 | rig-ship-2026-10-24-the-panel-probe-fails-a-ship-while-the-panel-starts | a good install reported failed | 1 |
| 15 | rig-host-2026-09-24-a-rollback-from-pypi-drops-the-local-litellm-fixes | rollback only warns | 2 |
| 16 | rig-host-2026-10-23-the-thin-pool-is-overcommitted-and-rig-storage-guard-has-no-setting-and-no-ratio | 158% thin overcommit, guard literals | 3 |
| 17 | rig-tests-2026-10-19-a-reviewer-test-fails-only-in-the-full-run | order-dependent test | 1 |
| 18 | rig-bridge-2026-10-22-a-room-whose-task-moved-on-closes-itself | rooms of a merged/split task stay paused | 3 |
| 19 | rig-panel-2026-10-24-a-stuck-room-reads-given-up-while-the-stall-guard-revives-it | wrong state wording | 2 |
| 20 | rig-panel-2026-10-20-an-unused-provider-reads-as-broken | unused provider shows "не працює" | 2 |

Left out on purpose (need their own plan): rig-bridge-2026-10-04-a-room-restarts-from-a-progress-file-not-an-heir (12 h),
rig-model-2026-10-05-one-policy-loop-on-the-routers-own-features (40 h), rig-core-2026-10-07-every-store-gets-one-entry-and-exit-point (16 h),
the rename rig-repo-2026-10-23 (after the current fixes, in a quiet window - owner 2026-10-24).

## Flagged as risky
- #5 author approves itself; #16 thin pool (a full pool wedges every guest); #12 Groq basket replaced; #14 install reported failed.
- rig-canvas-2026-10-13-the-canvas-session-key-shows-in-the-process-list - unverified from code.
- rig-dispatch-2026-10-14-preflight-reports-hook-drift-and-dispatches-anyway - real hook drift still dispatches (panel/worktrees.py:221).
- rig-model-2026-10-19-a-money-ceiling-holds-what-costs-money-and-holds-at-once - a burst can pass the ceiling by one 5-min interval; last-chance cap hard-coded 1.00 USD.
- Backlog hygiene: 28 proposals have no `severity`, and the values drift (critical/high/low/medium/normal beside major/minor/moderate).
