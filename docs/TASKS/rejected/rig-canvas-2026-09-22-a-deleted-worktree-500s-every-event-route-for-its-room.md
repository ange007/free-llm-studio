---
id: rig-canvas-2026-09-22-a-deleted-worktree-500s-every-event-route-for-its-room
title: a deleted worktree makes the canvas 500 on every event route for that room
severity: major
area: rig/canvas
status: proposed
opened: 2026-09-22
---

## What was measured

Room `902c23b8-38e4-4c82-b271-e7ce6ae839d2` (`pie-js-15-a-placed-object-is-a-dead-end`,
`execution_status: error`) is the only conversation the canvas holds. Its worktree
`/workspace/.worktrees/902c23b8-38e4-4c82-b271-e7ce6ae839d2/pie-js` has been deleted.

Every **per-conversation event route** for it now answers `500`, measured 2026-09-21 23:32 UTC from
the devtools host against `http://localhost:8000`:

```
GET /api/conversations/902c23b8-.../events/search?limit=1&sort_order=TIMESTAMP_DESC   500
GET /api/conversations/902c23b8-.../events/search?limit=1                             500
GET /api/conversations/902c23b8-.../events/count                                      500

{"detail":"Internal Server Error",
 "exception":"[Errno 13] Permission denied: '/workspace/.worktrees'",
 "error_id":"..."}
```

Three consecutive tries, three different `error_id`s, ~7 ms each — it is deterministic, not a
timeout or a load artefact. The routes that do **not** load an event service still work:

```
GET /api/conversations/902c23b8-...            200
GET /api/conversations/search?limit=40         200
```

From `docker logs agent-canvas`, the whole chain:

```
openhands/agent_server/dependencies.py:87        get_event_service
openhands/agent_server/conversation_service.py   _get_or_load_event_service
                                                 _get_or_load_event_service_locked
                                                 _start_event_service
openhands/agent_server/event_service.py:1010     start
pathlib/_local.py:722 mkdir
  FileNotFoundError: '/workspace/.worktrees/902c23b8-.../pie-js'
  FileNotFoundError: '/workspace/.worktrees/902c23b8-...'
  PermissionError: [Errno 13] Permission denied: '/workspace/.worktrees'
```

So: loading a room's event service **re-creates its working directory** with `mkdir(parents=True)`.
The room's own worktree is gone, so the walk climbs to `/workspace/.worktrees`, which the agent
server's user may not write, and the whole request dies with a 500.

## Why it matters

Three separate readers in this rig go blind on that room, and none of them says so:

1. **`room-outcome-audit`** — `error_classification()` reads the room's last
   `ConversationErrorEvent` for `classification.retryable`, and its whole retry policy branches on
   it. At 22:24 it had read `kind: agent_action, retryable: false` and printed *"A room's own error
   says trying again will not help."* After the worktree went, the same read 500s, `retryable`
   reads `None`, and the audit put a **hold** on the room — i.e. it is now retrying a room it had
   itself established cannot be helped by retrying. Measured on the panel: `held: true`,
   `held_attempts: 0`, `held_lane: review`.
2. **the panel's room list** — `dash_rooms()` has always called `/events/count` per room; with this
   500 the `steps` column reads **0** for a room that ran **609** events. That number was correct
   an hour earlier.
3. **`bridge.py`'s** `resume_hopeless` / `fatal_stop` read the same last event the same way.

The panel half of this was fixed in the same pass (`rig/.room-list-reads-at-a-glance.py`): the row
now carries `fail_unread` and the page renders *"причину не прочитати / cause could not be read"*
with the HTTP error in the tooltip, and a failed read is never cached. That makes the blindness
**visible**; it does not make it go away, and the audit's own decision is still being made on a
`None` it thinks means "no error".

## What is not yet known

- Whether `_start_event_service` needs the working directory at all to *read* events. Reading a
  room's event log should not require its checkout to exist — the events are in
  `~/.openhands/agent-canvas/conversations/<id>/events/`, which is intact here (609 files).
- Whether `/workspace/.worktrees` is meant to be writable by the agent server user, or whether the
  `mkdir` is simply wrong for a read path.
- How many rooms this has already silently affected. `oh-sandbox-reap` and the dispatch path both
  remove worktrees, so any reaped room is a candidate, and every one of them would have shown
  `steps: 0` and no error classification.

## Acceptance

- [ ] `GET /api/conversations/<cid>/events/search?limit=1` answers `200` for a conversation whose
      working directory has been deleted, with the room's real last event in it. Demonstrate on a
      disposable room: create it, let it write events, delete its worktree, read the route.
- [ ] `GET /api/conversations/<cid>/events/count` answers the real count for the same room.
- [ ] `room-outcome-audit`'s `error_classification()` returns `{kind, retryable, user_action}` for
      such a room rather than `None`, shown in its own journal line.
- [ ] The panel row for such a room shows a `fail_code` again rather than the `fail_unread` pill —
      that pill is the marker for exactly this fault and its disappearance is the proof.
- [ ] Say what happens to a room whose worktree is gone *and* which something tries to resume: if
      the resume must fail, it fails with a named reason, not a 500.

## Evidence

- `docker logs agent-canvas` on the devtools host (192.168.1.232), 2026-09-21 23:32 UTC,
  `error_id` `640f687fa2b043f6ae67f218d8d63433`, `3ac4c71dba334f3ea13af9dbf83cbd03`,
  `270698ade9524ca68ab88723235246fa`, `a80b3fb9d1824535ba60d191b1e2850f`.
- `journalctl -u room-outcome-audit`, 2026-09-21 22:24:28 — the classification it could still read.
- `GET http://127.0.0.1:8099/api/dash/rooms` — `"fail_unread": "HTTP Error 500: Internal Server
  Error"`, `"fail_retryable": null`, `"held": true`.

## Closed 2026-10-13 (triage): obsolete

Reason: cause was permission on /workspace/.worktrees; now mode 757, events/count answers for all 71 conversations; oh-provision:312-335 provisions it
