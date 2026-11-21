---
id: rig-state-2026-11-19-a-mergeable-task-on-an-auto-merge-project-always-says-when-or-why
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "Implemented by the deploy commit 565489a1 (2026-11-19), whose message did not name the task: every auto-merge skip records a reason; tests/test_automerge_untimed_has_a_reason.py, tests/test_automerge_reason_keeps_its_time.py. Closed by the 2026-11-21 triage."
source: review
severity: major
evidence:
  - "Live state, command: curl -s -H \"X-Panel-Token: ...\" on the panel's /api/state, field violations (read 2026-11-19 11:25 UTC): {code: automerge_untimed, key: components/vue-block-builder/vbb-8-usepagebuilderstore-is-split-into-modules-under-500-lines-s4-split-history-module-s4-add-history-contract-spec, detail: 'auto-merge has neither a time nor a reason', first_build 114157, builds 871}; the same task in tasks{} has state mergeable, next_actor rig, reason code merge_ok, automerge_at null, blocked_why '', holder room bc444edb, dispatch hold code ready_unmerged."
  - "devtools-stacks/rig-core/rigcore/state/invariants.py:57-58 - the violation is raised for a mergeable task whose next actor is the rig and that has neither automerge_at nor blocked_why; devtools-stacks/rig-core/rigcore/state/model.py:137 - blocked_why is read only from the goal's automerge_blocked, which devtools-stacks/rig-core/rigcore/merge/policy.py:229-246 (automerge_track_failure) sets only after a condition has failed on the same head for 1800 s."
  - "devtools-stacks/rig-core/rigcore/decide.py:174-185 (_automerge_rows) and devtools-stacks/rig-core/rigcore/decide.py:297 - a row under a project pause or merge hold, or with merge_ok false, is skipped before any schedule or failure is recorded, so none of the three fields is written for it. Which of these skips holds for room bc444edb was NOT determined (the goal record was not read)."
  - "Rig actions log, command: grep -a bc444edb: the room was dispatched 2026-11-16 22:55 and on 2026-11-17 05:08 a new dispatch for the same task was refused with 'green and review-approved but not merged - the task waits for the owner's merge'; nothing logged about auto-merge for it since."
acceptance: "tests/test_automerge_untimed_has_a_reason.py (new) passes and fails before the change: for a goal record on an auto-merge project that is mergeable and was skipped by each reason decide._automerge_rows or decide._auto_merge_pass can skip it for (a project pause or merge hold, merge_ok false, a stopped or refused hold on the head, a tripped breaker), the state built by state.model carries automerge_at or a non-empty blocked_why, and state.invariants.check_state returns no automerge_untimed for it; a row that is genuinely due and scheduled still reports its automerge_at."
generated_by: agent
proposed_on: 2026-11-19
files: devtools-stacks/rig-core/rigcore/state/model.py, devtools-stacks/rig-core/rigcore/state/invariants.py, devtools-stacks/rig-core/rigcore/decide.py
new_files: tests/test_automerge_untimed_has_a_reason.py
estimate_h: 4
assumptions:
  - "The cause for room bc444edb is one of the skips named in the evidence -> the room first reads the room's goal record (rig-ops record read, read-only) and says in the notes which one it was; if it is none of them, the acceptance above still holds for the others and the finding stays open with the new cause named."
  - "The fix is to record the reason where the skip happens (the same fields automerge_hold already writes) rather than to loosen the invariant -> the invariant stays as it is."
---

# A mergeable task on an auto-merge project always says when or why

## What it is / what it should become

vbb-8 stage s4 (room bc444edb) is green and approved on a project whose policy is auto-merge, and the state model shows it as mergeable with the rig as next actor, but it has no merge time and no reason. The invariant `automerge_untimed` has stood for 871 builds. Nobody is told what is being waited for: the rig thinks it will merge, the dispatcher holds the task as `ready_unmerged` for the owner's merge, and no code says which.

Each way the auto-merge pass can skip a mergeable row must leave one of the two facts the state reads (a time, or a standing reason), so the card and the invariant agree.

## How to check it is done

`python3 -m pytest tests/test_automerge_untimed_has_a_reason.py` passes; the new file fails on the base. Afterwards the live state's `violations` no longer lists `automerge_untimed` for the stage (read it the way the first evidence line does, without changing anything).

## Boundaries

Do not merge the room, do not edit its record by hand, do not restart the bridge or panel. The invariant itself (`invariants.py`) and the 1800 s rule for `automerge_blocked` are not changed. The other open violations in the same list (`stage_orphan` for several umbrellas) are separate findings.
