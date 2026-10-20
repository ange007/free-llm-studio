---
id: rig-panel-49-the-task-detail-view-has-the-claim-and-none-of-the-buttons
project: free-llm
source: owner-report
severity: major
evidence:
  - "Owner's own observation, verified live: opening a task's detail view (`showTask()`, the modal a click
    on a task slug opens) for `pie-js-15-a-placed-object-is-a-dead-end` shows the room's claim
    (`outcome: done`, a real note) but no review button, no independent-reviewer button, and no merge
    button anywhere in the modal - even though the room in question genuinely needs all three: it finished,
    claimed done, and has never been reviewed."
  - "The backend confirms it's a real gap, not a display bug: `GET /api/dash/task?project=...&task=...`
    (the endpoint `showTask()` calls) returns `reported: {state, note, quote, cid}` and nothing else about
    the room - no `merge_ok`, `merge_why`, `reviewed`, `room_id`, or `branch`. Those five fields are computed
    and returned by the *other* endpoint, `GET /api/dash/tasks` (plural, the per-project overview table),
    which is why the compact table row for this same task correctly shows a working review button while the
    detail modal for the identical task shows none."
  - "`drawTasks()`'s inline row renderer computes exactly the button this task needs:
    `const askRev = (x.room && x.room.room_id && x.room.branch && !x.room.merge_ok && !x.room.reviewed) ? ...`
    - all four conditions are true for `pie-js-15` today (confirmed against live data), so the row's own
    button renders correctly. `showTask()`'s modal has no equivalent markup at all - not missing data plus
    correct markup, or correct data plus missing markup, but both halves absent."
acceptance: "opening a task's detail view shows the same gate state and the same review/merge actions the
  project-overview row already shows for that task - proven by opening the detail view for a real
  finished-and-claimed room with no review yet, confirming the review button appears there and starting a
  real review from it works exactly the way starting one from the overview row does."
generated_by: owner-report
---

# One view got the buttons; the other only got the news

`rig-panel-34` gave the project-overview table a real gate: a claim pill, an open/shut gate pill carrying
`merge_why`, and a review button that appears exactly when a room has finished, claimed something, and has
not yet been reviewed. It works - confirmed live on `pie-js-15-a-placed-object-is-a-dead-end`, whose overview
row today correctly offers the review button. The task detail view - opened by clicking the task's own slug,
which is the natural place to go read a claim like "done" in full - only received the claim half of that
work. It shows what the room said. It gives nobody a way to act on it.

This is not a hard bug to place: `showTask()` and the overview row are two independent render functions
consuming two different endpoints, and the gate fields were added to only one of the two endpoints and only
one of the two renderers.

## What to do

**Backend**: `GET /api/dash/task` (singular) needs to return the same five fields `GET /api/dash/tasks`
(plural) already computes for a room on this task - `room_id`, `branch`, `merge_ok`, `merge_why`, `reviewed`.
Find where the plural endpoint computes them and reuse that, rather than writing a second calculation that
could drift from it (the same anti-drift shape used earlier tonight when `model-watch` and `prune_dead`'s
safety checks were unified instead of duplicated).

**Frontend**: `showTask()`'s modal HTML needs the same three elements the overview row already renders -
the gate pill (`merge_ok`/`merge_why`), and the review button under the same four-condition gate
(`room_id && branch && !merge_ok && !reviewed`). Reuse the row renderer's own template logic if it can be
shared cleanly rather than copy-pasted, since a copy is exactly how this gap opened in the first place.

Note the merge button (`mrg:`/`nomrg:`) itself lives in Telegram, not in either panel view today - only the
review button is a panel action currently. Confirm whether that's intentional (merge staying a
person-in-Telegram decision by design, per `rig-canvas-23`) or whether the modal should also grow a merge
action once `merge_ok` is true; don't assume, check what the overview row does for a room with `merge_ok:
true` today and match it exactly, no more and no less.

## Verification

Open the detail view for a real room that has finished, claimed an outcome, and has not been reviewed (the
live `pie-js-15` case is exactly this - use it, don't manufacture a synthetic one if a real one already
exists). Confirm the gate pill and review button now appear, and confirm pressing the button from the modal
actually starts a review the same way pressing it from the overview row does - not just that the button
renders.

## Execution log

**Backend, one computation instead of two.** `dash_tasks()` built the five gate fields in a dict literal
inside its own loop, which is why only the plural endpoint had them. They now come from `room_gate(seen,
room_id)`, and `room_gate_of(row)` selects the same five names back out of a row `dash_tasks()` already
built - so `task_detail()` returns the plural endpoint's own answer rather than a second calculation.
One list of names (`GATE_EMPTY`), one computation, two endpoints. `review-server` +`room_gate`,
`room_gate_of`, `GATE_EMPTY`; `dash_tasks()` and `task_detail()` both call them.

**Frontend, one renderer instead of two.** `gateBits(room)` renders the gate pill and the review button
under the same four-condition rule; `wireReview(root, after)` wires the click that posts
`{action: 'review', cid}` to `/api/dash/room`. `drawTasks()`'s row now calls both instead of its inline
copies, and `showTask()`'s modal calls the same two - the pill and button sit directly under the claim
they are about, and the modal closes itself before the page reloads under it.

**The merge button: no.** Measured against the shipped renderer, live in the browser:

```
gateBits({room_id:'x', branch:'b', merge_ok:true,  merge_why:'green + approved', reviewed:true})
  -> " <span class='pill' title='green + approved'>ворота відкриті</span>"
gateBits({room_id:'x', branch:'b', merge_ok:false, merge_why:'no review yet',    reviewed:false})
  -> " <span class='pill' ...>ворота закриті</span> <button class='pill btn' data-review='x' ...>рев'ю</button>"
```

With the gate open the row offers the pill and nothing else, and `/api/dash/room` accepts only
`run|stop|delete|review` - there is no merge action on this page to match. (`/api/decide`'s `merge`/`park`
pair belongs to the branch review panel, a different page.) So the modal grew no merge button: merge stays
a person's decision in Telegram, per `rig-canvas-23`. Since the two views now share one renderer, they
cannot disagree about this later.

## Live proof

`GET /api/dash/task?project=components/pie-js&task=pie-js-15-a-placed-object-is-a-dead-end`, after:

```json
"room": {"room_id": "14d01450-fade-4d18-b7ff-2db9c0517c15",
         "branch": "task/components-pie-js-pie-js-15-a-placed-object-is-14d01450",
         "merge_ok": false, "merge_why": "", "reviewed": false}
```

The modal itself, read out of the live page at `https://192.168.1.232:8100/dash` after clicking the
`pie-js-15` slug (second reading, once the gate had a reason to carry):

```
pill claim-done :: done
pill           :: ворота закриті :: title=рев'ю просило правки (кіл: 1) і схвалення не давало
pill btn       :: рев'ю          :: data-review=14d01450-fade-4d18-b7ff-2db9c0517c15
```

**Pressed, not just rendered.** Clicking that button in the modal:

```
/var/lib/review-server/actions.log
  16:45:11 reviewer asked 14d01450 -> task/components-pie-js-pie-js-15-a-placed-object-is-14d01450
/opt/stacks/oh-telegram/data/reviews/14d01450-....reviewer.json   (written, then consumed)
bridge log
  16:45:21 рев'ю: 0807d09c переведено на рівень review
  16:45:21 рев'ю: 0807d09c читає гілку task/components-pie-js-pie-js-15-a-placed-object-is-14d01450
  16:45:21 рев'ю: 14d01450: рев'ювера 0807d09c поставив на прохання панелі
```

That is `take_reviews()`'s panel branch, the same one the overview row reaches - the branch that sets
`review_cid` on the goal row. A real reviewer conversation was created from the modal.

## Found on the way

* **A reviewer's tooltip was cut at an apostrophe, and still is nowhere else.** `taskReviewHint` reads
  "поставити незалежного рев'ювера ..." and went into `title='...'` raw, so the browser closed the
  attribute at `рев'` and parsed the rest as attributes - the live button carried
  `ювера="" на="" гілку="" цієї="" кімнати=""`. In with `rig-panel-34`'s row fragment; fixed in
  `gateBits()`, which fixes it for both views at once. After: `title` complete, three attributes on the
  button (`class`, `data-review`, `title`).
* **Two reviewers started from this button returned no verdict at all, in 11 s and 26 s** (`0807d09c`
  16:45:21→16:45:32, `62aa0a4b` 16:49:22→16:49:48). No `вердикт інструментом` line, no findings:
  `reviewer_verdict()` read `execution_status == finished` and returned `VERDICT_NONE`, which
  `follow_reviewers()` treats as terminal - it incremented `review_rounds`, shut the gate with "рев'ю
  просило правки" and deleted the room. Nothing asked for anything. Earlier reviewers on this rig took
  ~2.5 min and returned a tool verdict (`12:00:14 вердикт інструментом: ok, знахідок 2`), and the gateway's
  four lanes were all `ok` at the time, so this is not a lane outage. Not this task's gap - the identical
  code path is what the overview row's button has always used - but it is a real one and wants its own file.
* The two phantom rounds that left behind were undone: `review_rounds` put back to 0 and `merge_why` back
  to "рев'ю не проходило", the state measured before the presses. `review_findings` was absent, so nothing
  a reviewer said was discarded - nothing had been said.
* **A real verdict did land on this branch**, from a reviewer started separately from Telegram while this
  was being verified: `16:53:56 рев'ю: вердикт інструментом: changes, знахідок 3`. The three findings are
  on the goal row - two `major` on `packages/element/src/pie-editor.ts:4152` and `:4184` (the preview still
  takes colour and width from the UI controls instead of calling `strokePreviewGeometry` from
  `@pie-js/plugin-draw`), one `minor` asking the task file for end-to-end evidence. So `pie-js-15` stays
  open with `review_rounds: 1`, `review_ok: false`, gate shut - which is the gate working, and which is
  what the modal now shows anyone who opens it.
