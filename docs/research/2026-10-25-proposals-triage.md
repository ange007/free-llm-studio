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

| # | id | problem | est h | status |
|---|---|---|---|---|
| 1 | rig-review-2026-10-24-a-superseded-record-keeps-a-reviewer-that-blocks-the-merge | old record's second review blocks an approved merge (`working`) | 2 | DONE 9561ce60 |
| 2 | rig-gate-2026-10-24-the-gate-charges-a-stale-base-to-the-branch | e2e gate judges the branch on its old base | 4 | DONE a6cea710 |
| 3 | rig-apphost-2026-10-24-a-room-tree-borrows-a-node-modules-built-for-another-path | `slotenv.nm_cache_put` publishes absolute links into /work: "65 files failed to load" | 3 | PARTLY (part 1 in 2ef87f96; sibling build and live measure open) |
| 4 | rig-merge-2026-10-24-a-reconcile-round-asks-a-merge-the-room-may-not-make | fixround tells a room to merge the base; the hook refuses `git merge` | 4 | OPEN |
| 5 | rig-review-2026-10-24-a-first-review-on-the-authors-model-counts-as-strong | an author can approve its own work | 1 | OPEN |
| 6 | rig-supervise-2026-10-24-a-room-that-edits-without-testing-is-nudged-at-the-merged-rooms-rank | edit-without-test nudge (data: merged p90 43, failed p90 252) | - | OPEN |
| 7 | rig-bridge-2026-10-21-a-cut-stage-is-briefed-with-findings-against-its-old-scope | old-scope findings contradict a narrowed stage | 2 | OPEN |
| 8 | rig-dispatch-2026-10-14-a-library-task-asks-for-app-e2e-its-room-cannot-run | library acceptance names an e2e the room has no tool for | - | OPEN |
| 9 | rig-dispatch-2026-10-23-the-queue-already-holds-tasks-the-readiness-check-would-refuse | eligibility never asks `taskready` | 4 | OPEN |
| 10 | core-planner-2026-10-24-a-lane-head-that-fails-every-room-call-stays-head | head step-down needs >=5 calls; 2 failed review calls stay head | 3 | PARTLY (code in core 7bfb9b5, pin 9fe33c74; day read open) |
| 11 | rig-model-2026-10-21-a-lane-that-times-out-moves-to-its-next-link | residual: context-window no-retry, tool-call-text per model | 3 | PARTLY (room_sticky only; no tool-call-text demotion) |
| 12 | rig-model-2026-09-22-discovery-calls-groqs-free-models-paid-and-provider-apply-writes-that | panel "add Groq" replaces a working basket | 2 | PARTLY (core 0113fe9, pin 9fe33c74; not measured by a call) |
| 13 | rig-model-2026-10-22-unstamped-gateway-rows-read-as-money | ~1/3 deployments without `price_class` read as paid | 2 | PARTLY (core 4355eed; ai_command and live read open) |
| 14 | rig-ship-2026-10-24-the-panel-probe-fails-a-ship-while-the-panel-starts | a good install reported failed | 1 | DONE 3e9ae90c (already in done/) |
| 15 | rig-host-2026-09-24-a-rollback-from-pypi-drops-the-local-litellm-fixes | rollback only warns | 2 | PARTLY (a409ef11; throwaway run open) |
| 16 | rig-host-2026-10-23-the-thin-pool-is-overcommitted-and-rig-storage-guard-has-no-setting-and-no-ratio | 158% thin overcommit, guard literals | 3 | DONE ab9ee8ea (already in done/) |
| 17 | rig-tests-2026-10-19-a-reviewer-test-fails-only-in-the-full-run | order-dependent test | 1 | OPEN |
| 18 | rig-bridge-2026-10-22-a-room-whose-task-moved-on-closes-itself | rooms of a merged/split task stay paused | 3 | DONE c22e8d9f (already in done/) |
| 19 | rig-panel-2026-10-24-a-stuck-room-reads-given-up-while-the-stall-guard-revives-it | wrong state wording | 2 | OPEN |
| 20 | rig-panel-2026-10-20-an-unused-provider-reads-as-broken | unused provider shows "не працює" | 2 | OPEN |

Left out on purpose (need their own plan): rig-bridge-2026-10-04-a-room-restarts-from-a-progress-file-not-an-heir (12 h),
rig-model-2026-10-05-one-policy-loop-on-the-routers-own-features (40 h), rig-core-2026-10-07-every-store-gets-one-entry-and-exit-point (16 h),
the rename rig-repo-2026-10-23 (after the current fixes, in a quiet window - owner 2026-10-24).

## Verified 2026-10-25 (evening)

Each shortlist task, every other P1 and every P2 proposed on or after 2026-10-14 was read against the branch `installed` (f41f41d5, core pin 698dd978),
read-only: acceptance against `git grep` and the history.
- DONE and closed (moved to `done/`): #1 (9561ce60) and #2 (a6cea710, f2190b3d). #14, #16 and #18 were already in `done/` (3e9ae90c, ab9ee8ea, c22e8d9f).
- PARTLY: #3, #10, #11, #12, #13, #15. The code part is in; what is missing is a live measure (#3, #10, #12, #13, #15), the `ai_command` read of the price
  class (#13), the sibling-build hazard (#3) or the per-model tool-call-text demotion (#11). Not closed: a live proof is part of each acceptance.
- OPEN: #4-#9, #17, #19, #20. Also OPEN, outside the shortlist: rig-host-2026-10-25-a-stack-env-falls-behind-rig-conf-and-no-install-notices (P1: rig-ship
  still lists rig-stack-env as NOT_LIVE, `fill` never rewrites a set value), rig-ship-2026-10-25-a-single-file-bind-mount-keeps-the-old-file-after-a-ship,
  rig-tests-2026-10-25-the-planner-goldens-are-red-on-the-installed-line (goldens last re-recorded 2026-10-23, before the 4355eed5 pin),
  rig-model-2026-10-19-client-faults-name-the-window-they-count, rig-host-2026-10-25-three-host-only-scripts-name-the-kit-and-live-in-no-repository.
- PARTLY outside the shortlist: rig-host-2026-10-25-secret-shaped-files-in-project-trees-are-world-readable (51b81a39 narrows and lists them; `.debris`
  copies are narrowed, not removed, and the VM 105 dry run is not recorded) and rig-host-2026-10-25-the-operators-hand-steps-of-the-day-become-script-steps
  (69027393, 531d90ad, 25e655c1, 51b81a39 reproduce the five steps; the VM 105 dry run is not recorded).
- OBSOLETE: none.

## Flagged as risky
- #5 author approves itself; #16 thin pool (a full pool wedges every guest); #12 Groq basket replaced; #14 install reported failed.
- rig-canvas-2026-10-13-the-canvas-session-key-shows-in-the-process-list - unverified from code.
- rig-dispatch-2026-10-14-preflight-reports-hook-drift-and-dispatches-anyway - real hook drift still dispatches (panel/worktrees.py:221).
- rig-model-2026-10-19-a-money-ceiling-holds-what-costs-money-and-holds-at-once - a burst can pass the ceiling by one 5-min interval; last-chance cap hard-coded 1.00 USD.
- Backlog hygiene: 28 proposals have no `severity`, and the values drift (critical/high/low/medium/normal beside major/minor/moderate).
