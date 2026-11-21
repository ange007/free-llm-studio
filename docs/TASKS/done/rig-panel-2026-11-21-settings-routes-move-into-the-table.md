---
id: rig-panel-2026-11-21-settings-routes-move-into-the-table
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "The nine settings and mechanism routes (provider, messenger, rigconf, settings, mech, room-key, dispatch-nudge, run-budget, room-switch) moved unchanged into rigcore/panel/routes_settings.py as post_* handlers registered with routes.post_route (the review-server imports the module so the decorators run); do_POST lost 55 lines. The run-budget Content-Length check stays in do_POST's preamble until the closing stage. tests/test_panel_routes_settings_2026_11_21.py (new, fails on the base) pins the paths and one refusal per route (dispatch-nudge takes any body, so it is pinned by its answer). Two source-reading tests follow the code: test_dispatch_nudge (wiring needles now also read routes*.py) and test_mechanism_trail (reads post_mech). The tests load the review-server first, because loading it replaces the rigcore modules. 230 root and 103 tier2 tests passed on CT 109 (inventory, the 20 files posting to these routes, review-server, ratchets incl. layers/legacy_panel and layout)."
source: measurement
severity: moderate
depends_on: rig-panel-2026-11-21-do-post-looks-routes-up-in-a-table
evidence:
  - "devtools-stacks/host-scripts/review-server:2514 - `do_POST` is 735 lines (2514-3248) with 33 `if parts.path == ...` route branches (measured 2026-11-21 by ast over origin/future: the file is 3353 lines, 71 module-level defs)."
  - "devtools-stacks/host-scripts/review-server:2841-3131 - the `/api/dash/room` branch alone is 290 lines and holds 15 `action` branches (run, pause, stop, delete, message, continue, requeue, abandon, review, admit ...)."
  - "devtools-stacks/rig-core/rigcore/panel/ already holds 55 split-out modules (dispatching.py, pageactions.py, taskedit.py, ...); the route code in do_POST is the part that never moved."
  - "devtools-stacks/host-scripts/review-server:2624-2684 - nine short branches, none above 15 lines (run-budget also reads Content-Length in the preamble at 2536: leave that line there)."
acceptance: "The new test of this stage fails before and passes after, the inventory test tests/tier2/test_panel_post_routes_2026_11_21.py stays green (every moved path is found in ROUTES), and the existing tests that post to these routes stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/host-scripts/review-server, devtools-stacks/rig-core/rigcore/panel/routes_settings.py
new_files: devtools-stacks/rig-core/rigcore/panel/routes_settings.py, tests/test_panel_routes_settings_2026_11_21.py
---

# The nine settings routes of do_POST move into the route table

## Why

One group of routes of `do_POST` moves into the route table (the table exists since the previous stage). Moving a group at a time keeps each diff a pure cut-and-paste a free model can check line by line.

## What changes

1. Create devtools-stacks/rig-core/rigcore/panel/routes_settings.py with one handler per route, each registered with `@route(path)` from rigcore/panel/routes.py. Routes: `/api/dash/provider`, `/api/dash/messenger`, `/api/dash/rigconf`, `/api/dash/settings`, `/api/dash/mech`, `/api/dash/room-key`, `/api/dash/dispatch-nudge`, `/api/run-budget`, `/api/dash/room-switch`.
2. How a moved handler is written (the pattern of the earlier events-loop split, tests/test_rigcore_loop_phases.py): a function `handler(ctx, data, caller)` in a rigcore/panel module, where `ctx` is the request handler (`self` of `do_POST`: `ctx._json(body, status)`, `ctx.headers`) and review-server's own globals are reached the way rigcore/panel/dispatching.py does it (`_legacy_panel.<name>`), never by a new import of the review-server file. The body of the branch is moved UNCHANGED: same statements, same order, `self.` -> `ctx.`, `return self._json(x, s)` -> `return ctx._json(x, s)`.
3. Delete the moved branches from do_POST (review-server lines at the time of the first read of this task: 2624-2684 (about 60 lines); read them again, earlier stages shift the numbers) and add the module to the imports at the top of the review-server so the decorators run.
4. Add tests/test_panel_routes_<name>_2026_11_21.py (named in `files`): it asserts the module's paths are in `routes.ROUTES` and, for each route, one refusal path with a fake ctx (a bad field answers the same status and error text as on the base - read it from the branch you move).

## How to verify

Run tests/tier2/test_panel_post_routes_2026_11_21.py first (it must be green before you start), then the new test, then the existing tests that post to these routes (grep -l the route path in tests/ and run those files).

## Out of scope

Any change of a route's behaviour, status code, JSON key or log line; do_GET; the auth, token and write_refused preamble of do_POST; renaming a route.

