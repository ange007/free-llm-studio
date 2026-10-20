---
id: rig-bridge-2026-09-22-telegram-room-cards-carry-no-lane-verdict-or-cause
title: Telegram room cards carry no lane, no verdict and no cause of death
severity: major
area: rig/bridge
status: proposed
opened: 2026-09-22
priority: P2
estimate_h: 3
triage: "room_lane/room_fail/room_verdict only in review-server 2301-2867; card_footer bridge.py:5847 shows no lane or fail_code (2026-10-13)"
---

## Why this is a task file and not a change

`devtools-stacks/oh-telegram/bridge.py` was owned by another agent during the pass that fixed the
panel side (2026-09-21 23:00–23:45 UTC), so it was not touched. The panel half is installed and
verified; this is the other half of the same complaint.

## The complaint

> "що ж далі робити щоб в нас не було 100500 зайвих незрозумілих кімнат в панелі і в ТГ?"

Both surfaces, and the Telegram one is the surface the owner actually looks at. Fixing only the
panel leaves the noisier half exactly as it was.

## What was measured

The panel's `GET /api/dash/rooms` now carries, per room, four fields the Telegram card has no
equivalent of (installed 2026-09-21, `rig/.room-list-reads-at-a-glance.py`):

```json
{"lane": "work",
 "lane_why": "tagged task, project, projects, branch",
 "origin": "panel-dispatch",
 "origin_why": "its own `source` tag says so",
 "verdict": "failed",
 "verdict_why": "MaxIterationsReached: Agent reached maximum iterations limit (300). - the canvas
                 classifies it as not worth another try",
 "fail_code": "MaxIterationsReached",
 "fail_detail": "Agent reached maximum iterations limit (300).",
 "fail_kind": "agent_action",
 "fail_retryable": false,
 "fail_unread": ""}
```

The Telegram card for the same room says `error`.

Every input these are computed from is already in `bridge.py`'s own reach, and most of it is
`bridge.py`'s own writing:

- `origin` — the `source` tag (`panel-dispatch`), or `reviewof`, which `start_reviewer()` writes,
  or the `projects`/`branch` pair `tags_mirror()` writes from the goal row (`TAG_FIELDS`).
- `lane` — machinery (`reviewof` or `parent_conversation_id`), work (`task`/`project`/`projects`/
  `branch`), loose (none of those, still running), debris (none of those, stopped).
- `verdict` — from `merged`, `mergeok`, `outcome`, the hold, and `execution_status`; every one of
  those is a tag `bridge.py` or `room-outcome-audit` already publishes.
- `fail_*` — the room's last `ConversationErrorEvent`, which `resume_hopeless`/`fatal_stop` in
  `bridge.py` **already read** for `classification.retryable`. The card just does not print it.

## Why it matters

Earlier the same day the room list carried four `hookguard-probe` test checkouts, and the owner
could not tell them from dispatched work. In the panel they now sort into a folded **Debris**
section with the reason on the fold. In Telegram every one of them still produces a card that looks
exactly like a real task, in the same chat, at the same size.

And the asymmetry is now a liability of its own: a person reading the panel and a person reading
Telegram get different accounts of the same room. The panel says "failed, MaxIterationsReached,
retrying will not help"; Telegram says `error`.

## What to build

1. **One shape, not two.** Either `bridge.py` imports the same four functions, or the panel exposes
   them and the bridge reads `GET /api/dash/rooms`. Do not write a second copy of the lane and
   verdict rules — two copies will drift, and the rules are the whole value here.
   `review-server`'s `room_origin()` / `room_lane()` / `room_fail()` / `room_verdict()` are pure
   functions over a tags dict and a row; they were written to be liftable.
2. **A card states its lane in its first line.** A reviewer card and a probe card must be
   distinguishable from a task card without reading the body.
3. **Machinery and debris do not get a card at all, or get a quiet one.** This is the only place in
   this proposal where something is genuinely suppressed, so it needs a rule that cannot swallow a
   failure: a room with `verdict` in (`failed`, `stranded`) always gets a card, whatever its lane.
   The panel's equivalent guard is that a folded section prints its own broken count.
4. **A failure card names the cause.** `fail_code`, `fail_detail`, and whether the canvas called it
   retryable. That is the "what killed it without opening the canvas" the owner asked for.
5. **`fail_unread` is not the same as no failure.** When the cause cannot be read the card says so.
   See `rig-canvas-2026-09-22-a-deleted-worktree-500s-every-event-route-for-its-room`: that read is
   500ing right now for the only broken room in the rig.

## Acceptance

- [ ] A dispatched task, a reviewer and a deliberately untagged probe room are opened; the three
      Telegram cards are visibly different in their first line, and the difference names the lane.
- [ ] A room that failed produces a card carrying its `fail_code` and whether retrying can help,
      and the card is produced **whatever lane the room is in**.
- [ ] A room whose cause of death cannot be read produces a card that says the cause could not be
      read, not a card that omits the failure.
- [ ] The lane and verdict a card shows are byte-identical to what `/api/dash/rooms` reports for the
      same room at the same moment — demonstrated on one room, both surfaces, one timestamp.
- [ ] Whatever is suppressed is listed, with the reason it is safe to suppress it.

## Evidence

- `GET http://127.0.0.1:8099/api/dash/rooms` on the devtools host after
  `rig/.room-list-reads-at-a-glance.py`, 2026-09-21 23:40 UTC.
- `devtools-stacks/oh-telegram/bridge.py`: `TAG_FIELDS` (8291), `tags_mirror()` (8315),
  `start_reviewer()` (10797), the `reviewof` read at 3960 and 15462.
- `devtools-stacks/host-scripts/review-server`: `room_origin()`, `room_lane()`, `room_fail()`,
  `room_verdict()`, immediately above `dash_rooms()`.
