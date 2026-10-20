---
id: rig-bridge-2026-09-30-a-re-dispatched-task-inherits-the-broken-branch
project: free-llm
source: operator
severity: important
evidence:
  - "Measurement run 2026-09-30 ~19:45 after s1-s4 went live. Room 69368c1b (vicus-prod-47) was dispatched fresh from
    the panel but continued task/vicus-vicus-prod-47-no-checkout-decbf9ea, the branch of failed room 8d7a5ef7. That
    branch holds 15 commits including deleted tests and an unlocked BenSampo dependency. Its last commit is 8 h old, so
    the new room added nothing. It reported outcome done ('Verified that TariffOrdersController::create() calls
    createCheckout...') while the measured run stayed 'vicus: Tests: 12 failed, 290 passed (657 assertions)', the
    same numbers as the broken branch."
  - "Room bae59ec2 (foundation-test-12) continued task/libs-foundation-foundation-test-12-theme-cor-ada09bb7 from old
    room ada09bb7. It reported done, and the run was never measured: 'theme-core: не дійшов прогін (зупинився раніше на
    іншому пакеті)'."
  - "s1 cannot help here: the new room's first snapshot IS the broken state, so it is its own 'best round'."
acceptance: "(1) A dispatch of a task whose earlier room ended badly (room-failures record, or merge_ok false with red
  or unmeasured run) starts from the project's target branch, or from the earlier room's best checkpoint
  refs/rig/best/<cid> when one exists and its run was better than the tip. It never starts from the failed tip. The
  old branch is kept under its name and not deleted. The card says which base was chosen and why.
  (2) Outcome 'done' is not accepted when the last measured run is red, or when the task's own project/package run
  was never reached. The room is told once ('your run is red / unmeasured: <line>') and the round counts as failed
  for s1/s3. merge_why says so. This joins the blocked/partial rule of the merge gate.
  (3) 'Run never reached the package' (stopped on another package first) is fixed or reported: the run for a task
  scopes to the task's package first.
  (4) Tests with fixtures shaped like 69368c1b and bae59ec2.
  (5) After install, the operator re-dispatches vicus-prod-47 and foundation-test-12 and checks the base on the card."
generated_by: operator
proposed_on: 2026-09-30
---

# A re-dispatched task inherits the broken branch

A task that failed is dispatched again and the new room continues the old room's branch, damage included. It then
declares the task done over the same red run.

## Outcome (rig, 2026-09-30)

- how: implemented on branch worktree-agent-a5a8480329c3133e7; not pushed, not installed. Item (5) is the operator's.
- base rule: an earlier attempt that ended badly (own outcome partial/blocked/wrong-task, `done` over a red or
  unmeasured run, or an open room-failures record) is not continued. The new room keeps a fresh
  `task/<project>-<task>-<cid8>` name and starts from the project's working branch (`base_branch()`, the merge
  gate's `into`), or from `refs/rig/best/<cid>` only when that checkpoint's measured run had strictly fewer failed
  tests than the old tip's. The old branch is untouched. Card line: `база: <ref> - <why>` (room tag `basenote`,
  dash row `base_note`, brief, rig-notify, dispatch answer).
- done rule: `done` with a red last run or a summary saying the task's package was never reached blocks the merge
  (`room_outcome_blocks`, so `merge_why` says it), the room is told once and `auto_fix_rounds` counts the round
  (`reject_done_over_bad_run`, read by s1 and the s3 ladder).
- (3): reported, not fixed. The unreached package is now named with the package the loop stopped on; selecting one
  package needs an `sk-run` change, filed as
  `proposed/rig-bridge-2026-09-30-the-workspace-test-run-cannot-be-scoped-to-one-package.md`.
- tests: `tests/test_redispatch_base.py` (69368c1b and bae59ec2 shapes, real git repo), rig-test-env tier 1 PASS on
  109 (slot `redispatch`).
- install: rigcore release first (`devtools-stacks/rig-core/install --ref <sha>`), then
  `rig/.a-re-dispatched-task-inherits-the-broken-branch.py` for review-server.
