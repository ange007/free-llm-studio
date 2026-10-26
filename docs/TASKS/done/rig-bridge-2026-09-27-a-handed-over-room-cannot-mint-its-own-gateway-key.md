---
id: rig-bridge-2026-09-27-a-handed-over-room-cannot-mint-its-own-gateway-key
project: free-llm-studio
source: measurement
severity: moderate
evidence:
  - "Room 61d5eee1 (hand-over heir of ea78bf37/pie-js-18, `maybe_auto_handover`, bridge.py) ran with
    `keyed: ''`, `key_alias: ''`, `calls: 0` even though it had run ~350 events - the panel could not
    attribute its spend at all, where its predecessor (panel-dispatched, `review-server`'s
    `dispatch_task`) had a room key from the start."
  - "Measured 2026-09-27 on the live oh-telegram container: `docker exec oh-telegram ls
    /var/lib/review-server/room-keys-token /usr/local/lib/free-llm` -> both `No such file or directory`.
    `compose.yaml`'s own volume list confirms it mounts neither path. `room_keys.py`'s own docstring
    already names bridge.py as one of 'two containers that cannot import this file'."
  - "`room_keys.mint()` needs the gateway's restricted management key
    (`/var/lib/review-server/room-keys-token`, 0600 root, host-only) to call `POST /key/generate` - a
    virtual key deliberately scoped to six management routes and nothing else (see the module's own
    docstring for the threat model). Only `review-server`, which runs directly on host 109 (not in a
    container), holds it."
  - "The backfill for 61d5eee1 done alongside this task's fix (bridge.py's tag inheritance) had to run a
    one-off script directly on host 109 - outside any container - importing `room_keys` the same way
    `review-server` does, because there was no other way to reach the token."
acceptance: "either (a) `oh-telegram`'s compose gains a read-only mount of the management token and
  `room_keys.py` and `maybe_auto_handover` mints+attaches a key itself, the same way
  `review-server.dispatch_task` does, proven on a live hand-over with a non-empty `key_alias`; or
  (b) `review-server` exposes a narrow, LAN-only endpoint (no new secret reaches the container) that
  mints and attaches a key for a given room id, and `bridge.py` calls it from `maybe_auto_handover`,
  proven the same way. Either way, a fresh hand-over's heir shows a non-empty `key_alias` in
  `/api/dash/rooms` without a manual backfill."
generated_by: rig-triage
proposed_on: 2026-09-27
priority: P1
estimate_h: 1
triage: "Option b shipped in 4a43fca8 (archive: «rooms: one builder, one lane owner, one key and one spend header for…»): bridge asks the panel (dispatch.request_room_key -> review-server room_key_action), tests test_one_room_builder and test_one_room_builder_panel; live heir with key_alias not shown (2026-10-18)"
status: done
resolved_on: 2026-10-26
---

# A handed-over room cannot mint its own gateway key

## Why it happened
`maybe_auto_handover` (bridge.py) creates the continuation room and, as of this pass, gives it back the
`project`/`inherit_of`/`task` tags it used to lose - but it still cannot give it a room key of its own.
Minting one means calling the gateway's `/key/generate` with a management-scoped virtual key that
deliberately lives in exactly one place (`/var/lib/review-server/room-keys-token`, host 109, outside every
container and every MEGA mirror) - by design, so that shipping it more widely never trades one incident
for a worse one. `oh-telegram`'s own compose file mounts neither that token nor the `room_keys.py` module
it pairs with, and mounting either into a container that talks to a less-trusted room's agent is a real
change to that credential's exposure, not a bridge.py-only patch - hence filing it rather than doing it
inline.

Until this is decided, every hand-over heir runs on the shared gateway key, tagged
`keyed: "no: bridge.py has no path to the gateway's management token from inside its container"` so the
panel can tell "unattributed" from "unread" - see `TAG_FIELDS` in bridge.py.

## What changes
Pick one:
1. Mount `/var/lib/review-server/room-keys-token` (ro) and `/usr/local/lib/free-llm` (ro) into
   `oh-telegram`'s compose, and have `maybe_auto_handover` call `room_keys.mint()` /
   `switch_llm` / `room_keys.remember()` itself, exactly as `review-server.dispatch_task` does today -
   the difference being the room is already running, not idle, so `switch_llm`'s reuse of the existing
   `usage_id` needs to be checked against a live room rather than assumed safe from the idle-room case
   `review-server` was written for.
2. Or add one endpoint to `review-server` (bound to the LXC's own address, not the internet-facing proxy
   network) that does the same three steps for a room id it is given, and have `bridge.py` call it. No
   new secret reaches `oh-telegram` either way - the token stays on host 109.

## Out of scope
Reusing the *predecessor's* already-minted key by copying its encrypted value into the heir's own canvas
profile was considered and rejected here: the value is a single gateway key, and `room_keys.revoke()`
(called by `room-outcome-audit`/teardown, keyed by the *predecessor's* cid) would delete it out from under
the heir the day the predecessor room is finally cleaned up - a delayed, hard-to-diagnose 401 rather than
the honest, visible gap this task describes.

## Note, 2026-09-27 (agent pass) - a second caller with the same need

Fixing `rig-bridge-2026-09-22-a-reviewer-is-watched-by-nothing` (bringing a reviewer under
`recover_conversation`'s protections) surfaced the identical gap on a second caller: `start_reviewer`
also cannot mint a room key for a fresh reviewer, for exactly the reason this file already names -
`oh-telegram` has no path to `/var/lib/review-server/room-keys-token` from inside its container. A
reviewer now carries `keyed: "no: reviewer, bridge.py has no path to the gateway's management token
from inside its container"` on its own goal record (same tagging convention `maybe_auto_handover`
already uses for a hand-over heir, mirrored into conversation tags via `TAG_FIELDS`), so the panel can
tell "unattributed" from "unread" for a reviewer too - but no second minting mechanism was built, per
this pass's own instruction. Whichever of the two options below is chosen should mint for a reviewer
the same way it mints for a hand-over heir: same token, same module, same caller shape - `start_reviewer`
just becomes a second call site alongside `maybe_auto_handover`, not a reason to design differently.

## Done (audit 2026-10-26)

Option (b) is built (4a43fca8: bridge asks the panel through dispatch.request_room_key to review-server room_key_action; tests test_one_room_builder, test_one_room_builder_panel). Live read 2026-10-26 from /api/dash/rooms: 26 bridge-origin rooms carry a non-empty key_alias, 4 reviewer and 67 panel-dispatch rooms too; the only 3 rooms without one are an error room and a finished room of 2026-10-14 and one paused panel-dispatch room of 2026-10-25, none a fresh hand-over heir.
