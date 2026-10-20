---
id: rig-panel-2026-09-29-tasks-load-slowly-and-review-fires-one-call-per-room
project: free-llm
source: measurement
severity: moderate
evidence:
  - "Live, 2026-09-29, https://192.168.1.232:8100/tasks, 1440x900, measured via
    `performance.getEntriesByType('resource')`: `/api/dash/tasks` took 2092ms to answer a 50,880-byte
    payload - the single slowest request observed on the panel during this audit."
  - "Live, https://192.168.1.232:8100/ (review page), same session, `performance.getEntriesByType('navigation')`:
    `loadEventEnd` at 5240ms after navigation start, across 19 resources totalling 184,112 bytes and 15
    `/api/` requests. Ten of those fifteen were individual `GET /api/dirty?cid=<uuid>` calls, one per
    open room shown on the page, fired as separate requests rather than one batched call (network log
    captured via `browser_network_requests`, ten distinct `cid=` values)."
  - "review-server's own comment (origin/main, near the /api/dirty handler) explains *why* it is
    per-room and not project-wide (rig-canvas-19: a room with its own worktree must not get the
    project-wide dirty count) - the fix here is to batch the per-room calls into one request, not to
    change what each one measures."
acceptance: "the review page's total load time (navigation start to loadEventEnd) is under 2.5s with
  10 open rooms shown, and the ten (or N) per-room dirty-status lookups are made as a single batched
  request rather than N separate ones - proven by a timing assertion plus a network-request-count
  assertion in rig/panel-smoke or an equivalent tier-3 check, run against a fixture or the live panel
  with a comparable room count."
generated_by: measurement
proposed_on: 2026-09-29
---

# /tasks answers slowly, and the review page fires one dirty-check per room

Two related but separable performance measurements from the same audit session:

1. `/api/dash/tasks` (used by `/tasks`) took 2.1 seconds to answer 50KB - noticeably slower than every
   other endpoint measured (most answered in well under 100ms).
2. The review page ('/') makes one `/api/dirty?cid=...` call per open room instead of one batched call
   for all of them - correct in what each call measures (per-room, not per-project, per the existing
   `rig-canvas-19` fix), but an N+1 pattern that adds up as the room count grows: ten separate round
   trips were observed for ten rooms in this session, contributing to a 5.2s total page load.

Neither is currently a page a user sits and stares at loading - the shell paints fast and data fills in
- but both are measured, real numbers worth fixing before the room count grows further, since this panel
is opened many times a day by its one operator.

## What changes

- Profile `/api/dash/tasks` to find what makes it slow relative to the panel's other endpoints (file
  I/O across many `docs/TASKS/*.md` files is the most likely candidate given what the endpoint reads,
  per `dash_tasks()` in review-server).
- Batch the review page's per-room dirty-status lookups into one request that accepts a list of `cid`s
  and returns per-room results, instead of N `/api/dirty?cid=` calls.

## Out of scope

Changing what "dirty" measures for an isolated vs. shared-checkout room (that logic is correct and
recently fixed per rig-canvas-19; this task is about the transport, not the semantics).

## Closed 2026-10-13 (triage): obsolete

Reason: live: /api/dash/tasks 0.001 s, 59 KB; no `/api/dirty` caller left in review-panel
