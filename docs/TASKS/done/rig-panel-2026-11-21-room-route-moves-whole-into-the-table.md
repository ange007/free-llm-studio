---
id: rig-panel-2026-11-21-room-route-moves-whole-into-the-table
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "/api/dash/room moved whole (all 15 action branches in one function, post_room) into rigcore/panel/routes_room.py; do_POST lost 289 lines. One deliberate change beyond a move: the three raw canvas HTTP calls of the branch (run, continue, delete) now go through rigcore.canvas.request + status_or_raise, because tests/test_no_raw_canvas_http.py holds raw calls in rigcore at 0 (the review-server was exempt, rigcore is not); same endpoints, bodies and status handling. Tests that read the old source or stubbed urlopen follow: test_panel_no_actions_while_a_room_works (reads routes_room.py), tier2 test_agentwork_delete_api (stubs canvas.request). tests/test_panel_routes_room_2026_11_21.py (new, fails on the base): path in ROUTES, short cid 400 which room?, a gone conversation answers the base's sentences with and without a later attempt. 172 root and 31 tier2 tests passed on CT 109 (inventory, the 14 files naming the route, review-server, ratchets)."
source: measurement
severity: moderate
depends_on: rig-panel-2026-11-21-task-routes-move-into-the-table
evidence:
  - "devtools-stacks/host-scripts/review-server:2514 - `do_POST` is 735 lines (2514-3248) with 33 `if parts.path == ...` route branches (measured 2026-11-21 by ast over origin/future: the file is 3353 lines, 71 module-level defs)."
  - "devtools-stacks/host-scripts/review-server:2841-3131 - the `/api/dash/room` branch alone is 290 lines and holds 15 `action` branches (run, pause, stop, delete, message, continue, requeue, abandon, review, admit ...)."
  - "devtools-stacks/rig-core/rigcore/panel/ already holds 55 split-out modules (dispatching.py, pageactions.py, taskedit.py, ...); the route code in do_POST is the part that never moved."
  - "devtools-stacks/host-scripts/review-server:2841-3130 - 290 lines, 15 action branches; tests/test_panel_no_actions_while_a_room_works_2026_10_15.py and tests/tier2/test_room_message_admission_api.py already post to it."
acceptance: "The new test of this stage fails before and passes after, the inventory test tests/tier2/test_panel_post_routes_2026_11_21.py stays green (every moved path is found in ROUTES), and the existing tests that post to these routes stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 4
files: devtools-stacks/host-scripts/review-server, devtools-stacks/rig-core/rigcore/panel/routes_room.py
new_files: devtools-stacks/rig-core/rigcore/panel/routes_room.py, tests/test_panel_routes_room_2026_11_21.py
---

# The /api/dash/room branch moves whole into the route table as one handler

## Why

One group of routes of `do_POST` moves into the route table (the table exists since the previous stage). Moving a group at a time keeps each diff a pure cut-and-paste a free model can check line by line.

## What changes

1. Create devtools-stacks/rig-core/rigcore/panel/routes_room.py with one handler per route, each registered with `@route(path)` from rigcore/panel/routes.py. Routes: `/api/dash/room` only: the whole 290-line branch (2841-3130) as ONE function `room(ctx, data, caller)` in the new module, still containing all 15 actions exactly as they are.
2. How a moved handler is written (the pattern of the earlier events-loop split, tests/test_rigcore_loop_phases.py): a function `handler(ctx, data, caller)` in a rigcore/panel module, where `ctx` is the request handler (`self` of `do_POST`: `ctx._json(body, status)`, `ctx.headers`) and review-server's own globals are reached the way rigcore/panel/dispatching.py does it (`_legacy_panel.<name>`), never by a new import of the review-server file. The body of the branch is moved UNCHANGED: same statements, same order, `self.` -> `ctx.`, `return self._json(x, s)` -> `return ctx._json(x, s)`.
3. Delete the moved branches from do_POST (review-server lines at the time of the first read of this task: 2841-3130; read them again, earlier stages shift the numbers) and add the module to the imports at the top of the review-server so the decorators run.
4. Add tests/test_panel_routes_room_2026_11_21.py: a `cid` shorter than 8 answers 400 `which room?`; a stub canvas that answers 404 for the conversation makes `run` answer the same text as on the base (see tests/test_a_note_sent_to_a_superseded_attempt.py for the stub); the path is in ROUTES.

## How to verify

Run tests/tier2/test_panel_post_routes_2026_11_21.py first (it must be green before you start), then the new test, then the existing tests that post to these routes (grep -l the route path in tests/ and run those files).

## Out of scope

Any change of a route's behaviour, status code, JSON key or log line; do_GET; the auth, token and write_refused preamble of do_POST; renaming a route.

