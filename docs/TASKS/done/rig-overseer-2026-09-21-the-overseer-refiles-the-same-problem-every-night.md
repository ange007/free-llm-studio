---
id: rig-overseer-2026-09-21-the-overseer-refiles-the-same-problem-every-night
project: free-llm
source: measurement
severity: major
evidence:
  - "Counted 2026-09-21 in `docs/TASKS/proposed/`: `rig-overseer` filed **12 drafts between 2026-09-17
    and 2026-09-20**, one batch per nightly pass, during a stretch when the rig itself dispatched
    nothing at all (last dispatch 2026-09-16 19:53 UTC)."
  - "Those 12 drafts are about roughly **4 distinct problems**. The panel/task-file ledger split gets four
    files: `2026-09-17-persist-task-panel-activity-to-task-files`,
    `2026-09-18-investigate-missing-task-file-audit-trail`,
    `2026-09-19-align-task-panel-with-task-file-ledger`,
    `2026-09-20-connect-panel-task-cards-to-the-task-file-ledger`."
  - "The dead-lane problem gets four more: `2026-09-17-revive-all-four-agent-lanes`,
    `2026-09-18-restore-reasoning-lane-connectivity`,
    `2026-09-19-resolve-lane-pause-announcement-vs-actual-lane-state`,
    `2026-09-20-revive-or-replace-the-dead-plan-lane`."
  - "Fault counters get two (`2026-09-17-reconcile-proxy-fault-counters`,
    `2026-09-19-reconcile-fault-counter-13-today-vs-0-in-rolling-window`); the long-tail failure cluster
    gets two (`2026-09-18-improve-nightly-bench-deployment-coverage`,
    `2026-09-20-investigate-failure-cluster-in-long-tail-deployments`)."
  - "`docs/TASKS/proposed/` now holds 50 open task files. Nothing in the nightly pass reads what is
    already filed there before filing again, and nothing closes a draft when its symptom stops."
acceptance: "A nightly `rig-overseer` pass that re-observes a symptom already described by an open file in
  `docs/TASKS/proposed/` updates that file (a new dated evidence line) instead of creating a second one.
  Proven by running two passes over the same unchanged fault and showing one file with two evidence
  lines, not two files. The existing duplicate sets above are merged down to one file each as part of
  this."
generated_by: measurement
proposed_on: 2026-09-21
---

# Four files, one problem, four nights running

The overseer is doing its job - it noticed the lanes were dead and it noticed the panel and the task
files disagree, on every pass, correctly. What it cannot do is recognise that it already said so
yesterday. So a fault that persists produces one new file per night, and the pile in
`docs/TASKS/proposed/` grows at the rate of the *problem's age*, not the number of problems.

The week of 2026-09-17 → 2026-09-20 shows this cleanly because the rig was otherwise idle: twelve drafts,
four problems, zero dispatches. Anyone reading the directory to decide what to work on now has to
de-duplicate it by hand first, which is exactly the cost that stops it being read at all.

Two things are needed, and the first is cheap:

- **Before filing, look.** Match on the symptom (the lane name, the counter, the pair of sources that
  disagree), not on the generated title - the four ledger files have four different titles for one fault.
  If an open file already names it, append a dated evidence line and stop.
- **Close what stopped.** A draft whose symptom no longer reproduces on a later pass should be moved out
  of `proposed/`, with the pass that cleared it recorded. Otherwise the pile only ever grows, and the
  files that describe live problems are buried under files that describe fixed ones.

## Closed 2026-10-11

Fixed by 04b268f5 (archive) ('the overseer reads what it already filed, and escalates a fault that keeps returning': the prompt carries what is filed and a recurrence appends a dated line) and 63bd3944 (archive: «track the overseer drafts in git, and fold twelve of them into four») (the existing duplicate sets were folded down, twelve drafts into four). Since then the directory holds one file per problem, with 'Folded in on 2026-09-21' sections where sets were merged.
