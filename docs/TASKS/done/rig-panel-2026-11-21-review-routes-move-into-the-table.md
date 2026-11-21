---
id: rig-panel-2026-11-21-review-routes-move-into-the-table
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "The seven review and inbox routes (ask, send, decide, comment, comment/drop, viewed, confirm) moved unchanged into rigcore/panel/routes_review.py; the card lookup they shared (task_by_cid, cid, load_draft, and the working guard for send and decide) is the helper _route_card. do_POST keeps only a card check for an unknown path so that path still answers 400 no such task / 404 no such path as before. tests/test_panel_routes_review_2026_11_21.py (new, fails on the base): paths in ROUTES, ask 501, every card route asks for a card, decide's unknown action. Two source-reading tests follow the code (test_panel_no_actions_while_a_room_works, test_panel_inbox_dead_cards). 159 root and 33 tier2 tests passed on CT 109."
source: measurement
severity: moderate
depends_on: rig-panel-2026-11-21-remaining-room-actions-become-functions
evidence:
  - "devtools-stacks/host-scripts/review-server:2514 - `do_POST` is 735 lines (2514-3248) with 33 `if parts.path == ...` route branches (measured 2026-11-21 by ast over origin/future: the file is 3353 lines, 71 module-level defs)."
  - "devtools-stacks/host-scripts/review-server:2841-3131 - the `/api/dash/room` branch alone is 290 lines and holds 15 `action` branches (run, pause, stop, delete, message, continue, requeue, abandon, review, admit ...)."
  - "devtools-stacks/rig-core/rigcore/panel/ already holds 55 split-out modules (dispatching.py, pageactions.py, taskedit.py, ...); the route code in do_POST is the part that never moved."
  - "devtools-stacks/host-scripts/review-server:3157-3164 - `/api/send` and `/api/decide` share a `task` lookup; `/api/confirm` and `/api/decide` post files to the bridge mailbox (3208-3247)."
acceptance: "The new test of this stage fails before and passes after, the inventory test tests/tier2/test_panel_post_routes_2026_11_21.py stays green (every moved path is found in ROUTES), and the existing tests that post to these routes stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/host-scripts/review-server, devtools-stacks/rig-core/rigcore/panel/routes_review.py
new_files: devtools-stacks/rig-core/rigcore/panel/routes_review.py, tests/test_panel_routes_review_2026_11_21.py
---

# The review and decision routes of do_POST move into the route table

## Why

One group of routes of `do_POST` moves into the route table (the table exists since the previous stage). Moving a group at a time keeps each diff a pure cut-and-paste a free model can check line by line.

## What changes

1. Create devtools-stacks/rig-core/rigcore/panel/routes_review.py with one handler per route, each registered with `@route(path)` from rigcore/panel/routes.py. Routes: `/api/ask` (3131-3156), `/api/send`, `/api/decide`, `/api/comment`, `/api/comment/drop`, `/api/viewed`, `/api/confirm`; the shared `task` lookup that `/api/send` and `/api/decide` read (3157-3160) moves with them as a helper.
2. How a moved handler is written (the pattern of the earlier events-loop split, tests/test_rigcore_loop_phases.py): a function `handler(ctx, data, caller)` in a rigcore/panel module, where `ctx` is the request handler (`self` of `do_POST`: `ctx._json(body, status)`, `ctx.headers`) and review-server's own globals are reached the way rigcore/panel/dispatching.py does it (`_legacy_panel.<name>`), never by a new import of the review-server file. The body of the branch is moved UNCHANGED: same statements, same order, `self.` -> `ctx.`, `return self._json(x, s)` -> `return ctx._json(x, s)`.
3. Delete the moved branches from do_POST (review-server lines at the time of the first read of this task: 3131-3248; read them again, earlier stages shift the numbers) and add the module to the imports at the top of the review-server so the decorators run.
4. Add tests/test_panel_routes_<name>_2026_11_21.py (named in `files`): it asserts the module's paths are in `routes.ROUTES` and, for each route, one refusal path with a fake ctx (a bad field answers the same status and error text as on the base - read it from the branch you move).

## How to verify

Run tests/tier2/test_panel_post_routes_2026_11_21.py first (it must be green before you start), then the new test, then the existing tests that post to these routes (grep -l the route path in tests/ and run those files).

## Out of scope

Any change of a route's behaviour, status code, JSON key or log line; do_GET; the auth, token and write_refused preamble of do_POST; renaming a route.

