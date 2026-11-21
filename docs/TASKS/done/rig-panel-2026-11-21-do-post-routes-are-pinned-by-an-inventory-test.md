---
id: rig-panel-2026-11-21-do-post-routes-are-pinned-by-an-inventory-test
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "tests/tier2/test_panel_post_routes_2026_11_21.py pins the POST routes of the review-server (32 distinct paths found in do_POST by ast, frozen; unknown path 404, no token 403, notices 400, short cid 400, run-budget 413); 6 passed on CT 109 on the base. It is the behaviour-unchanged proof for the later stages."
source: measurement
severity: moderate
evidence:
  - "devtools-stacks/host-scripts/review-server:2514 - `do_POST` is 735 lines (2514-3248) with 33 `if parts.path == ...` route branches (measured 2026-11-21 by ast over origin/future: the file is 3353 lines, 71 module-level defs)."
  - "devtools-stacks/host-scripts/review-server:2841-3131 - the `/api/dash/room` branch alone is 290 lines and holds 15 `action` branches (run, pause, stop, delete, message, continue, requeue, abandon, review, admit ...)."
  - "devtools-stacks/rig-core/rigcore/panel/ already holds 55 split-out modules (dispatching.py, pageactions.py, taskedit.py, ...); the route code in do_POST is the part that never moved."
  - "tests/tier2/test_panel_controls_api.py:36-47 - the existing helper that posts JSON to the real in-process review-server with the token."
acceptance: "tests/tier2/test_panel_post_routes_2026_11_21.py (new) passes on the base (it is a characterization test: it runs green before and after) and every route path found in do_POST is in its frozen inventory."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 2
files: devtools-stacks/host-scripts/review-server
new_files: tests/tier2/test_panel_post_routes_2026_11_21.py
---

# The POST routes of the review-server are pinned by an inventory test before anything moves

## Why

`do_POST` is one 735-line function (evidence 1) and nothing says which routes it answers, so a route lost in a move would show only in the panel. A test that lists the routes and exercises the cheap ones makes every later move provable.

## What changes

1. Create tests/tier2/test_panel_post_routes_2026_11_21.py following tests/tier2/test_panel_controls_api.py (the way a tier-2 test posts to the real review-server: the `_post` helper, the panel token, `conftest.add_conversation`).
2. Test 1 `test_the_post_route_inventory_is_frozen`: parse the review-server source with `ast`, collect every string literal compared to `parts.path` (`==` or `in (...)`) inside `do_POST`, and, when `rigcore.panel.routes` can be imported (it does not exist yet: catch ImportError), add `set(routes.ROUTES)`. The union must equal a frozen tuple written into the test (the 33 paths of evidence 1, read from the file on the base: `/api/dash/ide-key`, `/api/dash/notices`, `/api/packs`, `/api/dash/demo`, `/api/dash/provider`, `/api/dash/messenger`, `/api/dash/rigconf`, `/api/dash/settings`, `/api/dash/mech`, `/api/dash/room-key`, `/api/dash/dispatch-nudge`, `/api/state/poke`, `/api/run-budget`, `/api/dash/room-switch`, `/api/dash/project`, `/api/dash/task`, `/api/dash/task-hold`, `/api/dash/task-edit`, `/api/dash/agent-work`, `/api/dash/task-fix-suggest`, `/api/dash/new-project`, `/api/sync`, `/api/dash/add-task`, `/api/dash/room`, `/api/ask`, `/api/send`, `/api/decide`, `/api/comment`, `/api/comment/drop`, `/api/viewed`, `/api/confirm`, plus the ones the room finds by reading do_POST).
3. Tests 2-6, through the real server: an unknown path answers 404 `{"error": "no such path"}`; a POST without the panel token answers 403 for three different routes; `/api/dash/notices` with `action` other than `read` answers 400 `action must be read`; `/api/dash/room` with a `cid` shorter than 8 characters answers 400 `which room?`; `/api/run-budget` with a Content-Length above 4096 answers 413. Each asserts status AND the JSON body.
4. Do not edit the review-server.

## How to verify

`tests/tier2/test_panel_post_routes_2026_11_21.py` passes on the base and after every later stage; it is the 'behaviour unchanged' proof of the whole refactor.

## Out of scope

No other file.

