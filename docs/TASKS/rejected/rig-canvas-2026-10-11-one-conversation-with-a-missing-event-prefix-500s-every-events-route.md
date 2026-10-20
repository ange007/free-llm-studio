---
id: rig-canvas-2026-10-11-one-conversation-with-a-missing-event-prefix-500s-every-events-route
title: one conversation whose event log starts at 8 makes the canvas 500 on its events routes and logs three errors per read
severity: minor
area: rig/canvas
status: proposed
opened: 2026-10-11
---

## What was measured

agent-canvas log 2026-10-10 19:03-20:48, each line 18 times, all for one conversation
`8d342789-5d99-49ae-a9f6-32277159ce56` (title "продовження задачі", room of `libs/php-foundation`):

```
WARNING event_store.py:353  Event index gap detected: expect next index 0 but got [8, 9, 10, 11, 12, 13, 14]
ERROR   api.py:625          Unhandled exception on GET /api/conversations/8d342789-.../events/search
        ... get_event_service -> _start_event_service -> LocalConversation.__init__ -> state.create
            -> rebuild_view -> event_store.path_to_root -> get_index
        KeyError: 'Unknown event_id: f02366ce-775a-45a6-b3af-5206b9196bb6'
WARNING local_conversation.py:2795  Error closing agent: 'LocalConversation' object has no attribute 'agent'
```

On disk (`/home/openhands/.openhands/agent-canvas/conversations/8d3427895d9949aea9f632277159ce56/events/`):
7 files, `event-00008-...` to `event-00014-...`, all written within one second (2026-10-04 10:11:56-57),
marker `.eventlog-len-15.marker`. Event 8 is a `SystemPromptEvent` with `parent_id: "__root__"`. Events 0-7 do not
exist. The id `f02366ce` (event 13) IS on disk; the store indexes from 0, sees the gap, and leaves the id map empty,
so `rebuild_view` cannot find it and the event service never starts.

Of 123 conversation directories this is the only one whose first event is not 00000. Our patches are not the
cause: nothing under `devtools-stacks/canvas-workspace/` (`dedupe-reads.py`, `obs_trim.py`, `canvas_ui_tool.py`)
writes or renames files in a conversation's `events/` directory (`obs_trim.py` only unlinks its own `raw/*.txt`).
"Error closing agent" is the SDK's `close()` running on a `LocalConversation` whose `__init__` aborted before
`self.agent` was set - a consequence, not a second fault.

## Why it matters

Every events/search poll of that room (goal-watch, the reviewer, `fetch_events`) answers 500 and starts and tears down
an event service; goal-watch logs it each pass. The room is unreadable until the log is repaired or the conversation is
deleted. Cheap, but it repeats every pass for as long as the room is listed.

## What to do

1. Find what wrote the 7 files in one second on 2026-10-04 10:11 (a resume/condense rewrite, or the canvas crash
   recovery); the first 8 events are gone, so a crash during a rewrite is the first suspect.
2. A client-side guard: a room whose events route answers the `Unknown event_id` 500 is marked unreadable once
   (a row note) instead of being polled every pass.
3. Repair for this one room: renumbering is unsafe; delete the conversation through the API once its branch is
   merged or discarded.

## Acceptance

After the fix no `Event index gap detected` appears twice for the same conversation in `docker logs agent-canvas`
over 24 h, and goal-watch has no per-pass line for it.

## Closed 2026-10-13 (triage): merged into rig-canvas-2026-10-06-a-conversation-the-canvas-cannot-load-cannot-be-deleted

Every requirement and acceptance item was carried to the target under `## Merged from rig-canvas-2026-10-11-one-conversation-with-a-missing-event-prefix-500s-every-events-route.md (2026-10-13)`.
