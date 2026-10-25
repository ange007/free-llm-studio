---
id: rig-bridge-2026-10-22-a-room-whose-task-moved-on-closes-itself
project: free-llm
source: owner-request
severity: minor
priority: P2
estimate_h: 3
depends_on: []
evidence:
  - "2026-10-22: the panel showed 'ще 9: інші 4 · помилка 1 · пауза 4' - nine rooms doing nothing: paused pie-js-30-s2 / pie-js-32-s2 rooms (3a99eca4, cd6f0ac8, 725be743; their stage merged through another room 40-96 h earlier), a finished pie-js-40 umbrella room (52577c4c, its task split into stages), an idle pie-js-30-s3 room silent 47 h (fa6666f4). The owner had to ask what they were."
  - "The operator deleted 3a99eca4 and 52577c4c by hand (branches fully merged). cd6f0ac8 and 725be743 were kept: their branches carry 6 and 9 commits never merged (alternative attempts of a merged stage)."
acceptance: "(1) A room whose task merged through another room, was split (umbrella), or is in done/, and that has been silent for N hours (data, e.g. 6), is closed by the rig: its key revoked, its conversation deleted - only when its branch has nothing unmerged; a branch with unmerged commits is kept under an archive ref (refs/archive/rooms/<cid>) before the room goes, and the panel says so. (2) Rooms of a paused project are left alone. (3) A room that carries an open merge or decision card is never closed. (4) Tests; the panel's 'more' line lists only rooms that still mean something."
generated_by: operator
proposed_on: 2026-10-22
---

# A room whose task moved on closes itself

Rooms whose task merged elsewhere or was split stay on the canvas as paused/finished/idle forever, so the panel's room count is noise and the
owner has to ask what they are.

## Done (2026-10-25)

The closing passes already existed (`room-superseded-close`: superseded, task done, stale, unexplained) and were live (`STALE_SWEEP_DRY_RUN=0`), but
skipped every candidate as "uncommitted work": `git status` ran without `safe.directory` and answered 128 on every canvas-owned tree. The tree reading
is now `treekeep.holds_work` (an install alone is not work); a task split into stages counts as done for its rooms; rooms of a paused or held project
are left alone unless their task is done; the note of an ended room names the branch it leaves (the branch itself was always kept by `abandon`).
A room whose task has an open merge card is never ended (`owner` from `/api/now`, unchanged); the old attempt a card used to name (3059ae98) no
longer holds that card (`states.task_room` reads the `ready_unmerged` attempt). No archive ref: `abandon` deletes the conversation, not the branch.
