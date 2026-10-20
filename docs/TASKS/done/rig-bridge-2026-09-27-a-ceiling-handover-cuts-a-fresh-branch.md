---
id: rig-bridge-2026-09-27-a-ceiling-handover-cuts-a-fresh-branch
project: free-llm
source: measurement
severity: major
evidence:
  - "2026-09-27 12:17 UTC: room c19f5a55 (components/pie-js, pie-js-12) reached the second ceiling (0f14237 (archive: «fix: a running room past a second ceiling is now handed over like a…»),
    600 calls) and handed over. The bridge logged '7bdc36c3 успадкувала тему 13885 від c19f5a55', and
    7bdc36c3's goal record says inherit_of c19f5a55. But 7bdc36c3's branch is NEW:
    `task/pie-js-12-a-template-is-not--7bdc36c3` at 1d1c40b, 0 commits ahead of `future`. It even uses a
    different naming shape (no project slug). c19f5a55's branch
    `task/components-pie-js-pie-js-12-a-template-is-not--c19f5a55` holds the work: 3 ahead, last commit
    0272d07 at 12:17:37. So the heir restarted the task from the base, and pie-js-12 now has three branches
    (af4b7d15, c19f5a55, 7bdc36c3)."
  - "The earlier handover ea78bf37 -> 61d5eee1 (pie-js-18) DID keep one branch (the 'release-and-switch'
    step in maybe_auto_handover), so the ceiling path takes a different route, or that step fails when the
    predecessor is still running and holds the worktree."
  - "c19f5a55's goal record has task=None, so the panel's existing_task_branch() could not see it. That
    was patched in review-server 198357d (archive: «fix: a re-dispatch continues the branch that carries the task's work…»), falling back to the branch name and ranking by commits ahead,
    but the bridge-side cause stands."
  - "The operator stopped and then abandoned 7bdc36c3 (0 commits, clean tree) so that pie-js was not locked
    behind it."
acceptance: "a handover by ANY path (finished, error, MaxIterationsReached, the second ceiling) starts the
  heir on the predecessor's branch, in a worktree cut from that branch - never a new branch - and the heir's
  goal record carries task, project and branch; a failure to release the predecessor's worktree stops the
  handover with a notice instead of falling back to a fresh branch; a test in tests/ replays a
  ceiling handover on a scratch repo and asserts one branch; proven on the next real handover."
generated_by: measurement
proposed_on: 2026-09-27
---

# A ceiling handover cuts a fresh branch

"One branch per task" (9847040 (archive: «feat: one review item per task, and re-dispatch continues the task's…»)) is enforced on dispatch, but not on this handover path. A fallback that
silently starts over is worse than a refusal, because the room spends its whole budget redoing work that
already exists in git.

## Root cause

`maybe_auto_handover` created the heir FIRST - `start_conversation`'s native-tree path always mints a
fresh worktree and a fresh branch (`openhands/<cid>`, then renamed via `branch_name()`; there is no
other way left to get a native tree since `worktree_make` was removed, rig-canvas-25) - and only AFTER
that tried to release the predecessor's worktree and switch the heir onto its real branch. The release
ran a shell command and treated "the call did not raise" as success, without ever asking git whether
the branch had actually come free. When the predecessor was still `running` (exactly the second-ceiling
path: `/goal/stop` and `/pause` are fired but are not synchronous with the agent actually letting go of
its tree), the release silently did nothing, the switch on the heir's own tree then failed for the same
reason (`fatal: '<branch>' is already checked out at '<predecessor's path>'`), and the code logged a
one-line warning and carried on anyway - marking the heir handed-over while it stood on the branch
`start_conversation` gave it at birth. That branch's name comes from `branch_name()` too, fed the
handover's own `title` (blank on c19f5a55, whose goal record had `task=None`) rather than the
dispatcher's project-prefixed one (`rig_branch_name()` in review-server) - which is why 7bdc36c3's
branch came out with a different shape (no project slug) as well as being new.

## Progress (2026-09-27, this session)

Fixed in `devtools-stacks/oh-telegram/bridge.py` (md5 31400fb93246ce5a164a97b6d409cde9, installed live
on 109's `oh-telegram` bind mount, `docker restart`ed, logs clean):
- `release_task_worktree()`: releases the predecessor's worktree and verifies against `git worktree
  list` - never trusts "the command did not raise". Runs BEFORE the heir is created at all (moved out
  of the old post-hoc release-and-switch block), so a still-checked-out branch can never race the
  heir's own native-tree creation.
- A release that does not verify stops the whole handover with one `room_notice`
  (`handover_release_failed`) and mints no heir, no fresh branch - covers every path into
  `maybe_auto_handover` (`finished`, `error`+`MaxIterationsReached`, `error`+hopeless, the second
  ceiling), since they all funnel through this same trailing code.
- The heir's own switch onto the predecessor's branch is now also verified; a mismatch (parent
  released, switch still didn't land) undoes the heir (`abandon_heir()`) and refuses the handover
  instead of warning and continuing.
- `branch_task_id()` mirrors review-server's `task_id_from_branch()` (own copy, not an import - the two
  run in different containers) and `backfill_task_from_branch()` writes the predecessor's `task` field
  from its own branch name when blank, at the source, so the heir inherits a real task id and every
  later reader (the panel's `existing_task_branch()` included) sees it too.

Proof done this session:
- `tests/test_ceiling_handover_keeps_one_branch.py` (3 cases: a clean release lands the heir on the
  predecessor's branch with its real commit and exactly one `task/*` branch; a locked predecessor
  worktree (standing in for "still running") stops the handover with one notice and creates no heir;
  the pre-fix source, replayed the same way, reproduces the original bug - heir id returned, wrong
  branch). All three pass on a real Linux host (109); `rig/run-tests` tiers 1 and 2 pass in full
  alongside it (also updated `tests/test_handover.py`'s own stub to answer a real branch switch, since
  a mismatch there is no longer a warning).
- A replay run with the bridge's own installed functions (`release_task_worktree`, `branch_task_id`,
  `switch_to_branch`) against a real scratch repo, executed with `docker exec` inside the live
  `oh-telegram` container: a clean predecessor releases, the heir's worktree lands on the real branch
  carrying the real commit, exactly one `task/*` branch exists afterward; a locked predecessor is
  correctly refused and left untouched.

Not yet proven: a real live ceiling handover with this fix installed. No room reached the second
ceiling during this session, so this task stays in `proposed/` rather than moving to `done/` - move it
once a real handover is observed to keep one branch.

## Closed 2026-09-30

The 09-27 fix (release + verify before the heir) did not cover the whole of "never a fresh branch": on
2026-09-29 13:21 UTC room 8d7a5ef7 (vicus-prod-47-no-checkout) handed over to a11062a2 on a NEW branch
`task/vicus-prod-47-no-checkout-a11062a2`, and the canvas never knew a11062a2 (see
`rig-bridge-2026-09-29-a-handover-pauses-the-predecessor-before-the-heir-exists`). Fixed in
`rigcore/handover.py` + `rigcore/dispatch.py`: the heir is created with `keep_native_branch=True` (no
`task/<slug>-<cid8>` name of its own), confirmed by the canvas API, and only then does the predecessor
stop and release its tree; the branch is taken from the record, else the predecessor's own tree, else the
`inherit_of` chain. Proof: tests/test_handover_creates_and_confirms_the_heir_before_it_pauses.py (5) failed
against the old code and pass; tests/test_ceiling_handover_keeps_one_branch.py still passes (one
assertion updated for the new order); tier 1 on 109: 1445 passed. NOT exercised live: no natural
handover happened during this session ("proven on the next real handover" stays open until one does).
