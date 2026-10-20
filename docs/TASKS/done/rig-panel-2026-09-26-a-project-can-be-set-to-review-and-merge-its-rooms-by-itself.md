---
id: rig-panel-2026-09-26-a-project-can-be-set-to-review-and-merge-its-rooms-by-itself
project: free-llm
source: owner
severity: moderate
depends_on:
  - rig-bridge-2026-09-24-the-per-room-guards-follow-only-rooms-bound-to-a-telegram-topic
evidence:
  - "Owner request, 2026-09-26: for chosen projects the rig should review a finished room's task and merge it
    by itself. Today every room's ending waits for a person: goal-watch commits the room's work, runs the
    project's own tests, starts an independent reviewer and sends a card, and only the owner's 'merge'
    (panel or Telegram, one code path since d0724a9 (archive: «fix: the panel is where a room's card lives, and a merge says what…»)) merges."
  - "Everything an automatic decision would need already exists and is measured per room:
    - the gate's own test run, which can go green for components since 951cfbb (archive «fix - a component room's merge gate can go green»);
    - the reviewer's verdict with findings and severities;
    - `git merge-tree` against the merge target, the rule from c15d74f (archive «fix - a room is cut from, and merged into, the project's working branch») (.freellm/branch, else the
      checked-out branch);
    - the diff size and 'smells' on the card;
    - the key-shape scan on commit;
    - the check that the main tree is clean, which merges refuse without since d0724a9 (archive «fix - the panel is where a room's card lives, and a merge says what…»);
    - the preview build for demo projects."
acceptance: "for a project the owner switched to auto-merge in the panel, a room whose ending meets every
  condition is merged without a click - shown on its card as 'merged automatically' with the conditions
  that passed - after a stated delay during which the panel (and Telegram, if on) offer 'stop'; a room that
  misses any condition gets the normal card with the failed condition named; a project not switched on is
  unchanged; and a room cannot switch its own project to auto-merge (proven by a room that edits every
  file it can reach in its tree and still gets a manual card)."
generated_by: owner
proposed_on: 2026-09-26
---

# A project can be set to review and merge its rooms by itself

## Where the switch lives: outside the project, in the panel
The policy must **not** be a file in the project's repository. A room writes to its own branch. If the
policy lived in `.freellm/` inside the project, a room could grant its own project auto-merge, and the
next merge would make that permanent. So it is a per-project setting on the panel's own settings page,
stored on devtools beside the other panel settings. It is set by the owner and never read from a branch.

Three levels per project:
- **off** (default): as today.
- **auto-review**: the reviewer starts by itself (it largely does already), and the card comes with the
  verdict ready.
- **auto-merge**: as below.

## Conditions for an automatic merge (all of them)
1. The gate's test run for the room's tree is **green**, and it actually ran: "not measured" is not green.
2. The independent reviewer's verdict is **ok**, with no finding above *minor*. A verdict the owner
   overruled does not count.
3. `git merge-tree` against the merge target is **clean**.
4. The project's main tree is **clean**. The merge already refuses otherwise; here that is a condition,
   not an error.
5. The diff is **within limits**: files and lines under a per-project cap, and none of these paths
   touched:
   - database migrations;
   - CI and deploy files;
   - `.freellm/`, `compose.demo.yaml`, lock files;
   - any path the owner lists.
6. The key-shape scan is clean, and a preview (for projects with a demo) **built**.

If one condition fails, the owner gets the normal card, with the failed condition named first.

## The merge itself
- **A delay before it happens** (default 30 min, per project): the card says "merging automatically at
  HH:MM" with a **stop** button in the panel. Stop turns it back into a normal card.
- **The same `card_act()` path as a manual merge,** so the outcome, the teardown and the notes are
  identical. The card records "merged automatically" plus every condition with the value that passed.
- **Undo:** a "revert" action on a merged card creates a revert commit on the target and never rewrites
  history.
- **A daily cap per project** on automatic merges, so a runaway loop of small rooms cannot rewrite a
  project overnight.

## Tell the owner
- The notice goes in category *reviews*, so it obeys quiet hours: the merge still happens, and the
  message arrives in the digest.
- An automatic merge that then fails (refused, or conflict at merge time) is a notice of its own and
  falls back to the manual card.

## Progress (2026-09-27)

Both halves are installed on devtools (LXC 109) - `bridge.py` md5 `fe40807a`, `review-server` md5
`77cd9ab1` - via three idempotent `rig/.*.py` scripts:
- `rig/.the-review-to-fix-loop-runs-by-itself.py` - part 1, the review-to-fix loop (separate task,
  merged into the same session since it shares `project_policy()` with this one).
- `rig/.a-project-can-be-set-to-review-and-merge-its-rooms-server.py` - the per-project storage
  (`/var/lib/review-server/project-policy.json`, mirrored to `/opt/stacks/oh-telegram/data/`, never in
  a project's own tree) and the settings-page schema entries, one per known project.
- `rig/.an-auto-merge-project-merges-a-rooms-branch-by-itself.py` - the six condition groups, the
  delay+stop card, the daily cap, `revert`, and `merged_commits` tracking.

**Proven live:**
- The full settings -> `project-policy.json` -> mirror -> `bridge.project_policy()` wiring, both
  directions (set `components/vue-image-crop` to `auto-merge`, confirmed the bridge read it back
  correctly, set it back to `auto-review`). This caught and fixed a real bug: `project_policy()`
  seeded its running minimum with the default itself, so a project explicitly set to `auto-merge`
  could never beat "auto-review" it started at - every project silently read back as auto-review
  regardless of what the panel stored. Fixed (seed from the first project's own value instead).
- The decision function, `automerge_conditions()`, against two real merged rooms (`726380ef`
  components/vue-image-crop, `b93d37ef` components/jQuery.myData): both correctly evaluate every
  condition, and both correctly return "no" on `git merge-tree` (an already-merged branch reapplied
  against current master is a genuine conflict) - a real, explainable failure, not a stub answer.
- `card_act(cid, "automerge_stop", ...)` and `card_act(cid, "revert", ...)` against synthetic,
  clearly-labelled fixture conversations (never real rooms, deleted immediately after) - `stop`
  correctly clears the schedule and opens a fresh normal merge card; `revert` correctly refuses an
  unmerged room and correctly reports failure for a made-up commit (this also caught and fixed a
  second bug: the original success check sniffed the git output for the words "CONFLICT"/"error",
  which a `fatal: bad revision` never says and piping through `tail` had already thrown away the real
  exit code; it now greps an explicit `echo RC:$?` printed after the un-piped command).
- Every project the settings page now lists is a real, existing directory (`kontrl`, `vicus`,
  `libs/@foundation`, `components/vue-image-crop`, `components/jQuery.myData`, ... 22 total) - this
  also caught and fixed a bug: the first cut of `known_projects()` also listed stray root-level files
  (`AGENTS.md`, `README-mega-sync.md`, ...) as "projects" with their own policy dropdown; fixed with an
  `isdir` check, matching what `rig/AGENTS.md` itself already names as not-projects.
- Part 1's loop, live, on `decbf9ea` (vicus-prod-47, last verdict `changes`, 2 findings): triggering
  `auto_fix_round()` once moved the room from `execution_status: finished` to `running`, with the two
  findings verbatim in its fresh objective, and `auto_fix_rounds` in its goal record went `None -> 1`.

**Not done, plainly:** no room currently on `components/vue-image-crop` or `components/jQuery.myData`
qualifies for a full live merge (both existing rooms on those projects are already merged), and
creating a fresh one and waiting for a real green run plus a real independent review was judged out of
scope for this session (the research file's own numbers show that taking hours to days per room). Per
this task's own fallback, the decision function was proven against real records instead (above) and
the mechanics were proven with synthetic fixtures rather than a live merge. Left open, for whoever next
touches this: a genuine end-to-end run (schedule -> delay -> "merged automatically" card) on a real
qualifying room, and the "a room cannot grant its own project auto-merge" proof the acceptance line
asks for by name - architecturally true (the policy file lives on devtools, never mounted into any
room's sandbox), but not exercised by an actual room that tried.

## Closed 2026-10-11

Built by 2f48f8ac (archive: «feat: a project can be set to review and merge its own rooms, per…») (a project can be set to review and merge its own rooms, per project) and 1f39c931 (archive: «feat: an auto-merge project merges a qualifying room's branch by…») (an auto-merge project merges a qualifying room's branch by itself, after a delay), with 380e9349 (archive: «fix: auto-merge asks whether the review read the diff, and four…») / 8b0cc148 (archive: «fix: automerge_conditions() asks whether the review read the whole…») for the conditions (rigcore/merge/policy.py automerge_conditions(); tests/test_auto_merge_conditions.py).
