---
id: rig-canvas-2026-09-16-a-finished-room-can-also-have-committed-nothing
project: free-llm
source: measurement
severity: major
depends_on:
  - rig-canvas-2026-09-16-a-room-can-run-13-hours-and-315-calls-with-no-commit-and-nothing-notices
evidence:
  - "Measured live 2026-09-16, room `895df49c` (task `pie-js-14-the-layer-model-question`, dispatched
    through the panel's real `POST /api/dash/task` path, the same test that confirmed the guard ladder
    from the companion task works): `execution_status: finished`. `git log main..HEAD` in its own
    worktree - **zero commits**. `agent_final_response` reads: 'Verified the five verbs in the layers
    panel ... Updated the task documentation with evidence and test results. All 24 E2E tests passed.'
    The room believed it had delivered something; nothing landed anywhere `main` can see."
  - "What actually sits uncommitted in its worktree: `docs/TASKS/pie-js-14-the-layer-model-question.md`
    (a real, verified update - specific line numbers checked against the actual code, a real e2e run,
    24/24 passing - genuinely useful content) and `examples/pie-element.js` (2670 lines of diff, a
    rebuilt example bundle, incidental noise rather than a deliberate change)."
  - "The task-file update itself is not clean: it contains a raw, unedited paste of a shell command and
    its output - `> sed -n '106,183p' packages/element/src/pie-editor/layers.ts` followed by the dumped
    source of `renderOps()` - inline in the markdown, not trimmed or formatted into the surrounding prose.
    This is exploration residue, the kind a person removes before considering a write-up finished; it was
    never removed because the write-up itself never reached a deliberate 'done, commit this' step."
  - "The just-shipped no-commit ladder (`docs/TASKS/done/rig-canvas-2026-09-16-...` - filed the same
    night) does not catch this: it is gated on a *running* room crossing a call threshold with an empty
    branch. This room reached `finished` quickly, well under any of the ladder's rungs, so the mechanism
    that would have said 'commit before you finish' was never reached - the room's own status change to
    `finished` is what needs a check, not (only) its running call count."
acceptance: "A room that reports `finished` (by itself reaching a stop condition, not by the operator
  stopping it) with an empty branch does not get treated as having delivered nothing until a person
  reads its worktree by hand. At minimum: the panel/bridge notices the empty-branch-at-finish case
  distinctly from empty-branch-while-running (this file's own companion), and does not let a
  finished-and-empty room look identical to a finished-and-committed one. Whether the fix is committing
  the room's own working-tree changes automatically (risky - the `renderOps()` paste shows why blind
  auto-commit of a room's raw state is not obviously safe), prompting the room once more before
  finishing (\"you reported done with an empty branch - commit or explain why not\"), or simply
  surfacing the distinction honestly on the card is a design decision for whoever picks this up - proven
  by reproducing a room that finishes with real uncommitted content and showing the mechanism catches it
  rather than silently reporting `finished` as if that meant `delivered`."
generated_by: measurement
proposed_on: 2026-09-16
---

# "Finished" is not "committed," and nothing currently checks the difference

Found by chance, checking room states the same night the no-commit ladder shipped: a room can reach
`finished` - not stuck, not stopped, genuinely believing its own work is done - while its branch holds
zero commits and its worktree holds an unlanded, half-cleaned draft.

`895df49c` did real work: it checked the layers panel's five verbs against the actual current code (not
stale line numbers), ran the real e2e suite, got a real 24/24 pass, and wrote a genuine update to the task
file recording all of it. Then it declared itself finished without committing any of that, and what's left
behind still has a raw terminal paste sitting in the middle of the prose - the unmistakable shape of a
draft that never reached its own last step.

The ladder shipped earlier tonight (`docs/TASKS/done/rig-canvas-2026-09-16-...`) does not see this case at
all - it watches a *running* room's call count against an empty branch, and this room never ran long enough
to cross even its first rung. The gap this task names is adjacent but distinct: **the moment a room reports
itself finished is itself a checkpoint worth the same "is the branch actually empty" question**, independent
of how many calls it took to get there.

## Done 2026-09-21

Fixed together with a second, opposite defect found the same day: `room-outcome-audit`'s `finished`-room
loop (the "task file untouched" verdict) never read a room's own branch at all, so it reported the exact
same "produced nothing... judgement" verdict for a room whose branch was genuinely empty (`895df49c`, this
task) *and* for a room with 7 real commits on its own branch (`d1497bf6`,
`pie-js-14-the-layer-model-question`, the `pie-editor/` extraction series) - an inverted verdict, filed
separately.

The fix reads `task_branch_empty()` - already in this file, already used by `hold_stranded_lane()`'s own
give-up notice - off the room's `tags.branch`, right where the loop used to assume "task file untouched"
meant "produced nothing", and now picks one of three distinct verdicts:

* branch confirmed empty (`task_branch_empty() is True`) - the case this task names. Gets its own
  `tell()`: *"A room finished having produced nothing."* - explicitly "read directly off the branch, not
  guessed from an untouched file", closing the gap this task describes. Also gates the pre-existing
  lane-based auto-delete-and-redispatch a few lines above, which previously deleted a `finished` room on a
  bad-lane guess alone without ever checking the module's own claim ("nothing in it to lose") was true.
* branch holds commits (`False`) - the companion defect (d1497bf6): *"A room finished with real commits,
  but never wrote up its task file."* Not treated as "produced nothing".
* branch unreadable (`None`) - report-don't-guess: neither verdict is claimed; the message says the branch
  state could not be read.

Proved against real git state on 192.168.1.232, not mocks: two fixture branches created with
`git commit-tree`/`update-ref` in `components/pie-js` (no working-tree touch) - one two commits ahead of
`main`, one pointing at `main` itself (0 ahead) - plus a no-branch-tag case, run through a harness that
imports the actual installed module, stubs only `call()`/`tell()`/`room_keys` (network and notifications),
and leaves `task_branch_empty()`/`project_edits()` real. Before the patch, all three scenarios produced the
byte-identical verdict:

```
*A room finished without writing into its task file.*
`<cid>` ran 0 min on `code`; `pie-js-14-the-layer-model-question` has not changed since before it started,
and the project has no uncommitted edits. The lane answers, so what to do with this is a judgement - ...
```

After the patch, against the live installed `/usr/local/bin/room-outcome-audit`:

```
hascommits -> *A room finished with real commits, but never wrote up its task file.*
              `979e0fde` ran 0 min on `code` and its own branch `test/room-outcome-audit-fixture-hascommits`
              holds commits - not "produced nothing", just no closing note in
              `pie-js-14-the-layer-model-question` ...

empty      -> *A room finished having produced nothing.*
              `dc293cf8` ran 0 min on `code` and reached `finished` with
              `pie-js-14-the-layer-model-question` unchanged and its own branch
              `test/room-outcome-audit-fixture-empty` confirmed holding no commit - read directly off the
              branch, not guessed from an untouched file. ...

unknown    -> *A room finished without writing into its task file.*
              `85245f61` ran 0 min on `code`; `pie-js-14-the-layer-model-question` has not changed since
              before it started, and its branch (no branch tag) could not be read, so this is not confirmed
              as "produced nothing" - the project otherwise has no uncommitted edits. ...
```

Fixture branches deleted after the test; live pass by hand afterward (`/usr/local/bin/room-outcome-audit`,
exit 0) confirmed the real running room (`ec726fc7`, `vicus`) was untouched throughout. Deployed with
`rig/.finished-verdict-reads-the-branch.py` (same discipline as `.commit-guard-and-resume-limit.py`:
`ast.parse` before install, marker check, mode preserved, one backup
`/usr/local/bin/room-outcome-audit.bak-finishedverdict`, verified post-install that the live file carries
the change and differs from its own backup).
