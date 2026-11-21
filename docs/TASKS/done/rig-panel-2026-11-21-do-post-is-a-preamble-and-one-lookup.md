---
id: rig-panel-2026-11-21-do-post-is-a-preamble-and-one-lookup
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "do_POST is 44 lines (was 735): auth, write refusal, room-path gate, body bound, body, owner-start door, one dispatch_route lookup, and the unknown-path answer (400 no such task without a card, else 404). The one remaining route literal, run-budget's 4096-byte bound, became routes.BODY_LIMITS (registered in routes_settings), same 413 text. tests/test_do_post_is_a_lookup_2026_11_21.py (new, fails on the base): do_POST <= 90 lines, no route literal compared to parts.path except /api/auth/login, every path of the frozen inventory is a ROUTES key. The inventory test now imports the routes_* modules itself, so it does not depend on the review-server having been loaded. review-server-global-names.json needed no change. Whole tests/tier2: 293 passed; plus the six new root tests (124 passed with the stage tests and ratchets) on CT 109."
source: measurement
severity: moderate
depends_on: rig-panel-2026-11-21-review-routes-move-into-the-table
evidence:
  - "devtools-stacks/host-scripts/review-server:2514 - `do_POST` is 735 lines (2514-3248) with 33 `if parts.path == ...` route branches (measured 2026-11-21 by ast over origin/future: the file is 3353 lines, 71 module-level defs)."
  - "devtools-stacks/host-scripts/review-server:2841-3131 - the `/api/dash/room` branch alone is 290 lines and holds 15 `action` branches (run, pause, stop, delete, message, continue, requeue, abandon, review, admit ...)."
  - "devtools-stacks/rig-core/rigcore/panel/ already holds 55 split-out modules (dispatching.py, pageactions.py, taskedit.py, ...); the route code in do_POST is the part that never moved."
  - "The earlier stages of this refactor move the route branches: the stages with ids rig-panel-2026-11-21-*-move-into-the-table and the room-action stages."
acceptance: "tests/test_do_post_is_a_lookup_2026_11_21.py (new) fails on the base and passes after, and tests/tier2/test_panel_post_routes_2026_11_21.py stays green."
generated_by: agent
proposed_on: 2026-11-21
estimate_h: 2
files: devtools-stacks/host-scripts/review-server
new_files: tests/test_do_post_is_a_lookup_2026_11_21.py
---

# do_POST is a preamble and one lookup (closing stage of the route-table refactor)

## Why

After the stages before it, do_POST should only authenticate, read the body and look the route up. This stage proves it and pins it so a branch cannot creep back.

## What changes

1. Read do_POST: if any `if parts.path == ...` branch is left, move it into the matching rigcore/panel/routes_*.py module in the same way as the earlier stages.
2. Create tests/test_do_post_is_a_lookup_2026_11_21.py: by `ast`, `do_POST` in the review-server is at most 90 lines and contains no comparison of `parts.path` with a string literal except the login path and the `/api/auth/` prefix; every path of the frozen inventory in tests/tier2/test_panel_post_routes_2026_11_21.py is a key of `routes.ROUTES`.
3. Update tests/review-server-global-names.json only if tests/test_review_server_names_stay_resolvable.py and tests/review-server-global-names.json (the guard over names the review-server's globals must keep resolving) fail because a global is no longer used by the review-server; remove only what the guard says.

## How to verify

Run the new test, the inventory test and the guard test named above.

## Out of scope

The behaviour of any route.

