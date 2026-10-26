---
id: rig-host-2026-10-04-the-shared-checkout-watch-blames-a-room-that-never-wrote
project: free-llm-studio
source: measurement
severity: important
evidence:
  - "vicus main tree, 2026-09-29 10:21-10:36 UTC: TariffOrdersController.php, tariff-orders/Index.vue and TariffCheckoutContractTest.php were
    written into /opt/data/cloud/mega/Domains/vicus and stayed uncommitted five days, blocking the merges of three vicus-prod-47 rooms until the
    operator stashed them (stash@{0}). The writer was room decbf9ea (trajectory /opt/stacks/oh-telegram/data/trajectories/decbf9ea.json, a zip:
    file_editor str_replace on /workspace/vicus/app/Http/Controllers/Api/Panel/TariffOrdersController.php 10:20:59-10:21:14, on
    /workspace/vicus/resources/js/src/views/panel/tariff-orders/Index.vue 10:21:21-10:22:06, on /workspace/vicus/tests/Feature/Panel/
    TariffCheckoutContractTest.php 10:25:17-10:29:17, and one on /workspace/libs/php-foundation/src/Billing/Gateways/ManualGateway.php at 10:32:04),
    its working_dir being /workspace/.worktrees/decbf9ea-.../vicus. Its meta.json has hook_config null (created 2026-09-22, before the panel's dispatch
    sent a guard), so deny-shared-checkout-writes.py never ran."
  - "shared-checkout-write-watch (the net under that guard) pointed at room 8d7a5ef7, which only ever edited under /workspace/.worktrees/8d7a5ef7-.../vicus.
    It blames any room that had a worktree for the project and was running when the file's mtime fell - it cannot see a writer, and it reported the
    wrong room while the right one was `finished`."
  - "Fixed in the same change (rigcore): start_conversation refuses to create a room with no guard; gate.tree.room_tree_ready (the check every
    hand-off asks) refuses to send work to a room whose live hook_config has no pre_tool_use. No live room lacks a guard today (100 most recent read
    2026-10-04), so what is left is the detection."
acceptance: "shared-checkout-write-watch names the room whose trajectory holds the file_editor/terminal write to the path (not every running room
  with a worktree), says when that room has hook_config null, and its message tells the operator the one command that stashes the files; a
  test replays the 2026-09-29 shape (two running rooms, one writer) and names the writer."
generated_by: owner
proposed_on: 2026-10-04
priority: P1
estimate_h: 2
triage: "Watch still blames by room time window (host-scripts/shared-checkout-write-watch:329); no trajectory attribution, no hook_config-null note, no stash command, no two-room test; the 10-14 index escalation is separate (2026-10-18)"
---

# The shared-checkout watch blames a room that never wrote

See evidence. The write itself is closed (no unguarded room is created or sent work). What stays open is that the net under the guard attributed
the leak to the wrong room, so the five days were spent looking at a room that was innocent.

## Audit 2026-10-26 (REAL)

Still open 2026-10-26: host-scripts/shared-checkout-write-watch still blames by room time window; no trajectory attribution, no hook_config-null note, no stash command, no two-room test.
