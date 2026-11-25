---
id: rig-canvas-2026-11-25-the-conversation-list-hangs-every-few-hours
project: free-llm-studio
source: measurement
severity: moderate
evidence:
- 2026-11-25: the panel's `GET /api/projects` and `/api/inbox` took 60-95 s and `/api/dash/rooms` answered `{"error": "timed out", "rows": []}`.
  Both read `dash_rooms()`, which read `canvas_rooms(timeout=60)` = agent-canvas (the OpenHands agent-server) `/api/conversations/search`.
  After the canvas was restarted the same `/api/projects` answered in 0.3 s.
- agent-canvas stops answering `/api/conversations/search` for 15-30 min until the `canvas-watch` watchdog restarts it. Four restarts in 24 h:
  2026-11-24 09:25, 16:11, 22:12 and 2026-11-25 09:28 (one every 6-11 h).
- agent-server at the time: RSS about 1.4 GB, about 30 % CPU averaged over 11 h.
- `canvas-watch` needs 15 min of proof before it restarts, so each hang costs at least 15 min of dead pages and of every reader that asks the canvas
  which rooms exist (`canvas_rooms` is called by the panel, the dispatcher, the admission check and the worktree reader).
- log spam, same day: review-server logs `tree: 0e1a7e8b: not resumed - its tree ... is gone` about 70 times an hour for one vanished room
  (`rigcore/gate/tree.py` `room_may_run`, asked on every cycle).
acceptance: Name the thing that blocks the conversation search (a handler, a lock, memory, the conversation count) with a measurement taken while
  the canvas is hung, and change it so that no 6-11 h hang recurs over a week, or shorten the detection so `canvas-watch` restarts it within a few
  minutes. The panel's pages stay fast meanwhile (already done: see below).
generated_by: measurement
proposed_on: 2026-11-25
priority: P2
estimate_h: 4
triage: "the panel side is mitigated (dash_rooms waits CANVAS_WAIT_S and serves the last good rows stale); the cause in agent-server is not found"
---

# The conversation list hangs every few hours until the watchdog restarts the canvas

## What is done already

- `dash_rooms()` waits `CANVAS_WAIT_S` (8 s), then serves the last good rows marked `stale` with `age_s` and the reason in `error`; with no good rows
  it answers the error at once. `/api/projects` and `/api/inbox` carry `stale`, `age_s`, `rooms_error` and their pages show a one-line note.
- The `tree: ... not resumed - ...` line is logged once per room and reason (`gate/tree.py` `_say_not_resumed`), no longer on every cycle.

## What is not known: why the search stops answering

Measure next, in this order, while the canvas is hung (before `canvas-watch` restarts it) and once right after a restart:

1. The conversation count (`/api/conversations/search` total, and the count of directories under the agent-server's conversations folder), and
   how it grows between restarts. The canvas held about 270 rooms on 2026-11; a search reads every one of them.
2. The agent-server process: RSS and CPU every minute across a 12 h window (a restart resets it: is the growth monotonic from 0.3 GB to 1.4 GB+?),
   open file descriptors, thread count.
3. Which handler blocks: during a hang, `py-spy dump --pid <agent-server>` (threads and the line each waits on) and a timed request to a cheap
   endpoint (`/health`, `/api/conversations/<id>`) next to `/api/conversations/search`. If the cheap ones answer, the search handler alone is blocked
   (reading all conversation states from disk, a lock held by a running conversation); if none answers, the event loop is blocked.
4. Whether a running conversation (a long tool call, a large event log being serialised) coincides with the start of each hang: join the hang's
   start time with the room list and the rooms' event rates.
5. Whether pruning the ended rooms' conversations (the panel deletes ended rooms) before the hang window changes the interval.

## Why the watchdog is slow

`canvas-watch` waits 15 min of proof. Check whether a cheaper probe (the search itself with a 5 s timeout, three misses in a row) can shorten it
without restarting a canvas that is only busy; every restart resumes the live rooms (`canvas-lane-follow`), so a false restart is not free.

Clocks: this task adds none; `CANVAS_WAIT_S` (the panel's canvas wait) is registered in the waits registry as plumbing.
