# Runbook: the bridge `oh-telegram` becomes `studio-bridge`

Task `docs/TASKS/proposed/rig-repo-2026-10-26-the-bridge-is-studio-bridge.md`. Tool `rig/rig-rename-bridge` (check, move, rollback,
repo, inventory), tests `tests/test_rig_rename_bridge_2026_10_26.py`. It follows the repository rename: the quiesce, the hold, the file
owners, the procedure files and the CT 109 start order are explained in `docs/rig/rename-kit-runbook.md` and are not repeated here.

The name is one setting, `BRIDGE_STACK`: the stack's directory under `/opt/stacks`, its compose service and its container.
`rigconf.bridge_stack()` and `rigcore.common.config.bridge_stack()` read it, the hypervisor's `rigguests` and `rig-ship` hold the same default.
Until the window the default is the old name; `repo --apply` flips it, `move` writes the key into rig.conf (the way `KIT_DIR` was staged).

| Piece | Installer |
|---|---|
| the helper and every reader (default still the old name: a ship that changes nothing) | `rig/rig-ship` of the reader commit, BEFORE the window |
| CT 109: the stack directory and `data/`, its compose file, agent-canvas' webhook address, rig.conf's `RUN_SNAP_DIR`, `/etc/rig-backup.d/bridge.toml`, the two units that `docker exec` into it, `BRIDGE_STACK` | `rig/rig-rename-bridge move` (dev) |
| serv1: `BRIDGE_STACK` (rig-update reads it there); VM 105 and LXC 104 only if their rig.conf already has the key | `rig/rig-rename-bridge move` (hv, app, gw) |
| the new default, every other live literal, `devtools-stacks/oh-telegram/` -> `devtools-stacks/studio-bridge/` | `rig/rig-rename-bridge repo --apply` (one commit), then `rig/rig-ship` |

## Before the window (any day, the rig live)

1. Ship the reader commit (this branch). `rig/rig-rename-bridge check` must show no BLOCKER on CT 109: a BLOCKER about `bridge-dir` means the
   installed `rigconf.py` is older than the readers. The `literal` line then names only the files that hold the default.
2. Prepare the rename commit on a branch of `installed`: `rig/rig-rename-bridge inventory` (counts by class), `repo` (dry), `repo --apply`, commit,
   `rig/slot-test bridgerepo --full`. Re-run `repo` just before the window. The LiteLLM key alias prefix `oh-telegram-<chat id>`, the pinned `core/`,
   history and open tasks are not renamed.
3. `rig/rig-ship --plan-only <rename commit>`: its compose files must read as stack files that settle once the window has rewritten the live copy.
4. A fresh `rig-backup` (`bridge.toml` carries `data/` and `.env`) and `pct snapshot 109 pre-bridge-rename`. Write down `dispatch.mode`.

## The window

5. Panel: `dispatch.mode` = off.
6. `rig/rig-rename-bridge quiesce --apply`. This is rig-layout's quiesce of CT 109 alone: the hold the bridge obeys, the live rooms paused, the timers,
   the panel and the stacks stopped. Do not use `rig-layout quiesce` here: it also shuts CT 109 down, and this window needs it up. Run it again while it
   reports a live room.
7. `rig/rig-rename-bridge move`, read the steps, then `move --apply`. Refused unless CT 109 is quiesced. On CT 109, in this order, each journaled with its
   undo (segment `bridge`; names and paths only, never a file's text: the stack's `.env` holds tokens):
   1. `docker compose down` in the old directory;
   2. `docker tag` of the built image under the name compose will look for (no rebuild);
   3. `mv -T /opt/stacks/oh-telegram /opt/stacks/studio-bridge` (`data/` with `state.json` and the notices moves with it);
   4. the compose file's service and `container_name`, then every other stack's compose file that names the bridge (agent-canvas' `OH_WEBHOOKS`);
   5. rig.conf's `RUN_SNAP_DIR`, `bridge.toml` and the two units; `systemctl daemon-reload`;
   6. `BRIDGE_STACK=studio-bridge` in rig.conf; then serv1 (and VM 105, LXC 104 when they have the key);
   7. `docker compose up -d`, then the proof: the container runs, its webhook port answers by the container's own name, no Traceback in its log.
   Every rewritten file keeps its owner and mode (rig-layout's write). If the proof fails, **stop**: `docker logs studio-bridge`, then rollback below.
8. `rig/rig-rename-bridge unquiesce --apply`. The stacks come back under the new name (the quiesce's undo for the bridge asks rigconf where the stack
   lives when it runs); agent-canvas is recreated with the new webhook address. Run `rig/rig-rename-bridge verify`: the container, no Traceback,
   `/api/now` HTTP 200, and agent-canvas carrying the new address. `/api/now` is the panel's, and the quiesce holds the panel stopped, so this proof
   cannot run inside step 7.
9. Merge the rename commit, `rig/rig-ship <sha>`. The compose files and units are already live: rig-ship settles them (`settle_procedure`: the live
   copy equals the blob); anything that differs it writes, and says so.
10. **Gate**:
    - `rig/rig-rename-bridge check`: 0 changes on every host, and no `literal` line;
    - `rig/rig-layout check` clean; `rig/rig-ship` verify line `Tracebacks since ship: studio-bridge 0, review-server 0`;
    - `docker ps` shows `studio-bridge` and no `oh-telegram`; `/opt/stacks/oh-telegram` is gone; the next `stacks-backup` fills `devtools-stacks/studio-bridge/`;
    - one room runs end to end; a goal-watch tick passes (`goal-watch-run`); the owner's Telegram `/status` answers;
    - `rig/slot-test x --full` passes, and `test_no_old_bridge_literal_outside_history_once_the_window_has_run` now runs instead of skipping.
11. Panel: `dispatch.mode` back to the recorded value. Update `docs/OPERATOR.md` notes that name the old container, and the memory notes (by hand).

## Rollback (the rig still quiesced)

`rig/rig-rename-bridge rollback --apply` undoes the `bridge` segment in reverse (gw, app, hv, then CT 109: down the new stack, the directory back,
the rewritten files back, the old stack up), then `unquiesce --apply`. After an unquiesce, quiesce again first. Last resort: `pct snapshot 109`.

## What stays for one release, and what does not

- The old name stays in `rig/rig-rename-bridge` (`ALIASES`) and in history only. There is **no DNS alias** on the network: agent-canvas is recreated with
  the new address by the same window (unquiesce). Between the move and that recreate nothing posts to the bridge: the canvas is stopped.
- Not renamed: the LiteLLM key alias `oh-telegram-<chat id>` (it is a name in the gateway's key store; `hooks.env` and the lane gates match it), the
  `oh_telegram` key in rig-update's panel probe, the pinned `core/`, the narrow-files record of old modes.
- A recorded `devtools-stacks/inventory-devtools.json` is a snapshot and keeps the name it was taken under.
