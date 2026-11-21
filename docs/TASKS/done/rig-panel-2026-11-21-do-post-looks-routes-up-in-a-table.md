---
id: rig-panel-2026-11-21-do-post-looks-routes-up-in-a-table
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "rigcore/panel/routes.py holds the route table: ROUTES, the decorator (post_route, not route: tests/test_rigcore_layers.py wants every rigcore def name unique and scout.py has route) and dispatch_route (not dispatch: dispatcher/panelio.py has it). The three smallest branches (ide-key, notices, state/poke) moved unchanged as post_* handlers, do_POST has one lookup after the owner-start block. tests/test_panel_route_table_2026_11_21.py (new, fails on the base) pins the three as a subset of ROUTES, since later stages add routes. 97 root tests and 73 tier2 tests passed on CT 109 (inventory test, auth, idekey, state, review-server, names-stay-resolvable, one-place, core-greps, owner-names, identical-copies, raw-canvas, layers incl. the _legacy_panel ratchet, layout). The stray grep.exe.stackdump that stage 1 committed by mistake is removed here."
source: measurement
severity: moderate
depends_on: rig-panel-2026-11-21-do-post-routes-are-pinned-by-an-inventory-test
evidence:
  - "devtools-stacks/host-scripts/review-server:2514 - `do_POST` is 735 lines (2514-3248) with 33 `if parts.path == ...` route branches (measured 2026-11-21 by ast over origin/future: the file is 3353 lines, 71 module-level defs)."
  - "devtools-stacks/host-scripts/review-server:2841-3131 - the `/api/dash/room` branch alone is 290 lines and holds 15 `action` branches (run, pause, stop, delete, message, continue, requeue, abandon, review, admit ...)."
  - "devtools-stacks/rig-core/rigcore/panel/ already holds 55 split-out modules (dispatching.py, pageactions.py, taskedit.py, ...); the route code in do_POST is the part that never moved."
  - "devtools-stacks/host-scripts/review-server:2552-2558 and 2672-2674 - the three branches this stage moves, 3 + 5 + 3 lines."
acceptance: "tests/test_panel_route_table_2026_11_21.py (new) fails on the base and passes after the change, and tests/tier2/test_panel_post_routes_2026_11_21.py plus tests/test_review_server_names_stay_resolvable.py stay green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 3
files: devtools-stacks/host-scripts/review-server, devtools-stacks/rig-core/rigcore/panel/routes.py
new_files: devtools-stacks/rig-core/rigcore/panel/routes.py, tests/test_panel_route_table_2026_11_21.py
---

# do_POST looks a route up in a table: the table, the dispatcher and the first three routes

## Why

The first step of the route table: a dict from path to handler in rigcore.panel, one lookup in do_POST, and the three smallest routes moved through it, so the pattern is proved before the rest follows.

## What changes

1. Create devtools-stacks/rig-core/rigcore/panel/routes.py: `ROUTES = {}`, a decorator `route(path)` that registers a handler in it, and `dispatch(ctx, parts, data, caller)` that calls `ROUTES[parts.path](ctx, data, caller)` when the path is there and returns True, else returns False.
2. How a moved handler is written (the pattern of the earlier events-loop split, tests/test_rigcore_loop_phases.py): a function `handler(ctx, data, caller)` in a rigcore/panel module, where `ctx` is the request handler (`self` of `do_POST`: `ctx._json(body, status)`, `ctx.headers`) and review-server's own globals are reached the way rigcore/panel/dispatching.py does it (`_legacy_panel.<name>`), never by a new import of the review-server file. The body of the branch is moved UNCHANGED: same statements, same order, `self.` -> `ctx.`, `return self._json(x, s)` -> `return ctx._json(x, s)`.
3. Move into routes.py, registered with `@route(...)`: `/api/dash/ide-key` (review-server:2552, calls `ctx.ide_key(data, caller)`), `/api/dash/notices` (2554-2558), `/api/state/poke` (2672-2674). Delete those three branches from do_POST.
4. In do_POST, immediately before the first remaining `if parts.path == ...` branch (after the `_ownerstarts` block, line ~2551), add `if _panel_routes.dispatch(self, parts, data, caller): return`, with `_panel_routes` imported at the top of the file beside the other `rigcore.panel` imports.
5. Create tests/test_panel_route_table_2026_11_21.py: `routes.ROUTES` has exactly the three paths; `dispatch` returns False for an unknown path and calls the handler once for a known one (a fake ctx recording `_json`).

## How to verify

tests/test_panel_route_table_2026_11_21.py (new) fails before and passes after; tests/tier2/test_panel_post_routes_2026_11_21.py and tests/test_review_server_names_stay_resolvable.py and tests/review-server-global-names.json (the guard over names the review-server's globals must keep resolving) stay green.

## Out of scope

The other 30 routes; any behaviour change; the preamble of do_POST.

