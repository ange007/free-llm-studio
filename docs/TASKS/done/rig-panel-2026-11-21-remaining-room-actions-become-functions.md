---
id: rig-panel-2026-11-21-remaining-room-actions-become-functions
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "message, continue, requeue, abandon and review became _act_<name> next to the four of the previous stage, and admit (which only answers ok after the gates above it) is _act_admit reached through the same table at the point where the old branch sat; _ACTIONS has all ten keys. post_room is the preflight plus one lookup, 83 lines. The block bodies are unchanged. tests/test_panel_routes_room_2026_11_21.py extended: ten keys, post_room under 90 lines (ast), an unknown action answers the base's text. 177 root and 31 tier2 tests passed on CT 109."
source: measurement
severity: moderate
depends_on: rig-panel-2026-11-21-room-actions-become-a-table-of-functions
evidence:
  - "devtools-stacks/host-scripts/review-server:2514 - `do_POST` is 735 lines (2514-3248) with 33 `if parts.path == ...` route branches (measured 2026-11-21 by ast over origin/future: the file is 3353 lines, 71 module-level defs)."
  - "devtools-stacks/host-scripts/review-server:2841-3131 - the `/api/dash/room` branch alone is 290 lines and holds 15 `action` branches (run, pause, stop, delete, message, continue, requeue, abandon, review, admit ...)."
  - "devtools-stacks/rig-core/rigcore/panel/ already holds 55 split-out modules (dispatching.py, pageactions.py, taskedit.py, ...); the route code in do_POST is the part that never moved."
acceptance: "The new test of this stage fails before and passes after, the inventory test tests/tier2/test_panel_post_routes_2026_11_21.py stays green (every moved path is found in ROUTES), and the existing tests that post to these routes stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 4
files: devtools-stacks/host-scripts/review-server, devtools-stacks/rig-core/rigcore/panel/routes_room.py
new_files: devtools-stacks/rig-core/rigcore/panel/routes_room.py, tests/test_panel_routes_room_2026_11_21.py
---

# The remaining room actions (message, continue, requeue, abandon, review, admit) become functions in the table

## Why

One group of routes of `do_POST` moves into the route table (the table exists since the previous stage). Moving a group at a time keeps each diff a pure cut-and-paste a free model can check line by line.

## What changes

1. Create devtools-stacks/rig-core/rigcore/panel/routes_room.py with one handler per route, each registered with `@route(path)` from rigcore/panel/routes.py. Routes: inside routes_room.py: `message`, `continue`, `requeue`, `abandon`, `review`, `admit` become `_act_<name>` and are added to `_ACTIONS`; `room()` is then only the preflight and one lookup.
2. How a moved handler is written (the pattern of the earlier events-loop split, tests/test_rigcore_loop_phases.py): a function `handler(ctx, data, caller)` in a rigcore/panel module, where `ctx` is the request handler (`self` of `do_POST`: `ctx._json(body, status)`, `ctx.headers`) and review-server's own globals are reached the way rigcore/panel/dispatching.py does it (`_legacy_panel.<name>`), never by a new import of the review-server file. The body of the branch is moved UNCHANGED: same statements, same order, `self.` -> `ctx.`, `return self._json(x, s)` -> `return ctx._json(x, s)`.
3. Delete the moved branches from do_POST (review-server lines at the time of the first read of this task: the blocks after `delete` in room(); read them again, earlier stages shift the numbers) and add the module to the imports at the top of the review-server so the decorators run.
4. Extend tests/test_panel_routes_room_2026_11_21.py: `_ACTIONS` has all ten keys; `room()` is under 90 lines (ast); an unknown action answers what the base answers.

## How to verify

Run tests/tier2/test_panel_post_routes_2026_11_21.py first (it must be green before you start), then the new test, then the existing tests that post to these routes (grep -l the route path in tests/ and run those files).

## Out of scope

Any change of a route's behaviour, status code, JSON key or log line; do_GET; the auth, token and write_refused preamble of do_POST; renaming a route.

