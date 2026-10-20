# A reviewer room's link opens the task page with a 400

Owner, 2026-10-04: «Не вдалося прочитати задачу: 400 /api/dash/task-page?cid=f2f056fd».

- Зараз renders stuck rooms as links (the live-review-2 fix) to `/task?cid=<room>`. Reviewer rooms are included, for example f2f056fd («рев'ю: pie-js-24-s15-add-image-object») and 771df0f5.
- `/api/dash/task-page` answers `400 {"error": "which task, in which project?"}` for a reviewer room, by short or full cid, because a reviewer room has no task or project of its own.
- The live-review-2 fix agent noted it had not checked what the link shows for a reviewer room.

## Acceptance
- `rigcore/panel/taskpage.py` resolves a reviewer room to the task it reviews: the parent room's task and project, through the reviewer record (`review_cid` / the reviewer's parent). The page opens that task with the Review section expanded, and marks which reviewer room it came from.
- A room id that resolves to no task gives a Ukrainian page message with a link to the room. Never show a raw 400 text.
- A short cid prefix works when it is unique.
- No page renders a link it has not proved resolves. A tier-2 test walks every room link from `/api/now` and `/api/inbox` and expects 200.
- The two stuck reviewer rooms themselves are retired by the review-loop fix (`rig-review-2026-10-04-*`, watchdog handles `stuck`). This task is only about the link.

## Outcome (rig, 2026-10-04, panel batch 5)

Done.

- `rigcore/panel/roomref.py` resolves a link: a task room to its own task, a reviewer's room to the task it reviews (`review_of`, from its goal record or
  the canvas row), a unique short prefix to the room. What it cannot resolve is a code (`bad_ref`, `unknown`, `ambiguous`, `no_task`), answered as
  `{error, code, room}` with 400 (not a room id) or 404; the task page words the code in Ukrainian with a link to the canvas.
- The answer carries `from_reviewer`; the page marks it in the header and opens the Review section expanded (a phone too).
- `tests/tier2/test_panel_batch_5_api.py` walks every room id `/api/now` and `/api/inbox` hand out (including the stuck reviewer rooms) and expects 200.
- Found on the way: on 109 the tier-2 fixture read the host's real bridge state (`/opt/stacks/oh-telegram/data/state.json`), so the inbox of a fixture listed
  live rooms (94b176d9). `tests/conftest.py` `load_review_server` now points the bridge state, the mirror, the dispatcher directory and the gateway
  address at scratch values.
