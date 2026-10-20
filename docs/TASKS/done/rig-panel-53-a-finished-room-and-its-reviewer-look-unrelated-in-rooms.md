---
id: rig-panel-53-a-finished-room-and-its-reviewer-look-unrelated-in-rooms
project: free-llm
source: measurement
severity: major
evidence:
  - "Owner's own report, 2026-09-13: a task's review shows as its own separate entry in the panel, and
    the main task above it reads as finished, even though it is actually waiting on review and merge."
  - "Root-caused live against the real `pie-js-15-a-placed-object-is-a-dead-end` room. Two different
    canvas conversations exist for this one piece of work: the work room `14d01450...`
    (`execution_status: finished`) and its reviewer `dd30194b...` (`execution_status: running`),
    started by the panel's own review button."
  - "The project-overview table (`dash_tasks()`/`drawTasks(rooms)`) and the task-detail modal
    (`showTask()`) already carry the gate correctly since `rig-panel-49`: both show the pill
    (`merge_ok`/`merge_why`) and the review button from the shared `gateBits()`/`room_gate()`. The
    **Rooms tab** (`dash_rooms()`/`drawRooms()`) is a third, separate view of the same conversations
    that was never given this - its `one()` function computes `status`, `task`, `project` from the raw
    canvas record and nothing else: no `kind_of()`, no `review_of`, no `merge_ok`/`reviewed`. A reviewer
    conversation therefore lists as an ordinary row, sorted by its own `updated` time, with no visible
    link to the room it is reviewing - and the work room's row shows only `statusPill('finished')`,
    which is true of the agent's own execution and says nothing about whether the work was accepted."
  - "This is the same conflation `rig-panel-49` fixed in the other two views, in the one place that fix
    did not reach."
acceptance: "the Rooms tab shows a reviewer row visibly attached to the room it reviews (not a bare,
  same-looking row), and a work room's status pill there does not read as done when merge_ok is false -
  proven by opening the Rooms tab on a real room with a pending review (pie-js-15 or its successor) and
  confirming both are legible at a glance, the way the owner's report says they are not today."
generated_by: measurement
---

# The third view never got the gate the other two did

`rig-panel-49` gave the project-overview row and the task-detail modal a shared gate renderer
(`gateBits()`/`room_gate()`) so "finished" (the agent stopped) and "done" (reviewed, mergeable) could not
be confused in either. The **Rooms** tab (`dash_rooms()` on the server, `drawRooms()` in the page) is a
third rendering of the same underlying conversations - the one a person watching live activity actually
uses - and it was never touched: it has no `kind`, no `review_of`, no gate fields at all. A reviewer
conversation shows up there as an ordinary row, indistinguishable from real work except by its title text
and (if you know to look) an older-than-expected `created` time, and the room it is reviewing shows a bare
`finished` pill with nothing next to it to say a review is still pending.

## What to build

`dash_rooms()`'s `one(conv)` (in `review-server`, around where it builds `"status"`/`"task"` from
`conv.get(...)`) needs the same three pieces of information `tasks()`'s `item_of()` already derives for
the cards page: `kind_of(tags)` (task vs review, from whether `review_of` is set), the branch (already
read for `own_checkout`), and - for a `kind == "task"` row - the gate (`room_gate()`, the same function
`gateBits()` already calls elsewhere). `drawRooms()` then needs to render a reviewer row visibly under or
beside its parent (a `review_of` badge/link is enough; full nesting is not required) and to append the
gate pill next to a task row's status, the same pill `gateBits()` already produces, so `finished` next to
a shut gate does not read as `finished` alone.

Read `dash_rooms()`, `drawRooms()`, `room_gate()`/`room_gate_of()` and `kind_of()` (all in
`review-server`) before changing anything, and verify against a live room with a real pending review
(`pie-js-15` still qualifies as of this writing: `merge_ok: false`, a live review round already landed)
rather than a synthetic one.

## Closed

Root cause confirmed live before changing anything: `dash_rooms()`'s `one(conv)` built `status`/`task`/
`project` from the raw conversation and nothing else. Confirmed the raw shape too - a reviewer's own
tags carry `reviewof` (not `review_of`; `bridge.py`'s `TAG_FIELDS` mirrors the goal record's `review_of`
under that compacted name), so `kind_of()` needed a small adapter dict at the call site rather than being
called on `tags` directly. `mergeok`/`mergewhy`/`reviewok` are already on a room's own tags (written by
`bridge.py`'s `publish_merge_gate()`), so `room_gate(tags, conv["id"])` needed no `record_outcome()` call
first - that call is for the `outcome`/`outcomenote` pair only and would have PATCHed every room's tags
on every Rooms-tab refresh for no reason.

**What changed**, all in `/usr/local/bin/review-server` (backend and the page's embedded JS are the same
file): `one(conv)` now computes `kind` (`kind_of()`, unchanged) and, for a `kind == "task"` row, merges
`room_gate()`'s five fields flat into the row (`room_id`, `merge_ok`, `merge_why`, `reviewed`; `branch`
was already there) - no second computation, the identical function `gateBits()` already calls for the
other two views. `drawRooms()` calls `gateBits(r)` next to a task row's status pill, wires the review
button that pill may now render (`wireReview($("rooms"))`, missing before - the button would have done
nothing), and gives a reviewer row a badge naming the room it reviews, linked to that room's own canvas
conversation when the parent is still on the same page. Two new dictionary keys (`roomReviewOf`,
`roomReviewOfHint`), uk and en.

Deployed with `rig/.panel-rooms-gate.py` (idempotent, `ast.parse`-checked on the patched text before
install, mode preserved). One process error during the pass: the backup (`review-server.bak-panel53`)
was not written by the first live run - the script's `main()` went straight from read to patch to
install with no backup step, a real gap against this rig's own discipline. Caught before it mattered:
the untouched pre-patch bytes were still held locally, pushed to LXC 109 as
`/usr/local/bin/review-server.bak-panel53` immediately after (`md5sum` on both sides:
`ab9ebaf2999f48b208e6eaa5c1f014ee`, matching), mode `755` restored to match the live file. The script
itself does not yet write this backup; a future patch script copied from this one should add the step
rather than repeat the gap.

**Verified live, 2026-09-13**, on LXC 109 (`review-server` restarted, `active (running)` confirmed,
`ast.parse` clean both before and after restart):

- `GET /api/dash/rooms` for the two rooms named in this task's evidence:
  `14d01450-fade-4d18-b7ff-2db9c0517c15` now carries `"kind": "task", "merge_ok": false, "merge_why":
  "рев'ю просило правки (кіл: 5) і схвалення не давало", "reviewed": false` alongside
  `"status": "finished"` - the review round count moved from 1 (task-writing time) to 5 by verification
  time; the rig runs review cycles continuously and this did not need to be held still to prove the fix.
  The original reviewer named in the evidence (`dd30194b...`) had already been cleaned up by the time of
  verification (a live rig, not a fixture) - a new one, `0c9da800-d337-471b-a5c4-6922955336ba`, was live
  instead, carrying `"kind": "review", "review_of": "14d01450-fade-4d18-b7ff-2db9c0517c15"`.
- The same two rows, read out of the live page at `https://192.168.1.232:8100/dash`, Rooms tab (browser
  snapshot, not just the API): the `0c9da800` row shows *рецензує* with a link on `14d01450` pointing at
  `http://canvas.local/canvas/conversations/14d01450-fade-4d18-b7ff-2db9c0517c15` - the reviewer visibly
  tied to the room it reviews, not a bare look-alike row. The `14d01450` row shows `finished` next to
  *ворота закриті* (title: `рев'ю просило правки (кіл: 5) і схвалення не давало`) and a `рев'ю` button -
  `finished` no longer reads as done alone. A third room with no review yet (`93547f2e`, also `finished`)
  correctly shows no gate pill and only the button, matching what `gateBits()` has always done for a
  room with an empty `merge_why` in the other two views - this task changed nothing about that rule,
  only which view gets to call it.
- The task detail row for `pie-js-15` on the same page (project-overview table, untouched by this task)
  still reads the same gate through its own existing path - the same information now agrees across all
  three views instead of only two.

Applied identically to the mirror, `devtools-stacks/host-scripts/review-server` (`ast.parse` clean); the
diff against the live file afterward showed only pre-existing, unrelated drift already present before
this task (`APP_HOST`/`rigconf`, a `DEFAULT_LANG` docstring note, a `task_detail()` comment, and demo-URL
building - all outside anything this task touched), confirming the patch landed identically on both
sides.
