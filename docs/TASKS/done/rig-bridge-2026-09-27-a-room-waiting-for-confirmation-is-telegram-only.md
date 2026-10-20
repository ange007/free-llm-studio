---
id: rig-bridge-2026-09-27-a-room-waiting-for-confirmation-is-telegram-only
project: free-llm
source: owner
severity: important
status: done
resolved_on: 2026-09-27
outcome: "acceptance met live 2026-09-27: a scratch conversation (20613403-be37-432a-8bf9-c66d87b7d5cc,
  no project, armed with the rig's own ConfirmRisky/HIGH policy) was made to run
  `rm -rf /tmp/rig-confirm-probe-*` on a path that does not exist. Its analyzer flagged the pattern
  and the room went to `waiting_for_confirmation`. The panel - both /dash's room row and the review
  list's item and card - showed the state, the pending action (`terminal: rm -rf
  /tmp/rig-confirm-probe-*`) and its risk (`UNKNOWN`), with two buttons. Rejected from the panel with
  a reason; the bridge's take_reviews() picked up the `.confirm.json` file, called
  respond_confirmation(), and the room read back `execution_status: idle` - confirmed both by the
  canvas API directly and by the panel re-rendering the row as an ordinary idle room with no confirm
  UI. Screenshots in this task's evidence/. Scratch conversation deleted afterwards."
evidence:
  - "measured 2026-09-27: room 61d5eee1 (components/pie-js, a handover continuation of pie-js-18) went
    to execution_status waiting_for_confirmation - its security analyzer (confirmation_policy
    ConfirmRisky, threshold HIGH) flagged `rm -rf packs/* examples/* screenshot.png`. bridge.py's
    offer_confirmation() (~line 5061) and respond_confirmation() (~line 4849) only ever spoke through
    Telegram; the panel showed nothing. The operator rejected it by hand in Telegram with a reason;
    the analyzer was right - the reviewer had asked to UNDO that deletion."
  - "a purely panel-dispatched room (no Telegram topic at all) got neither a Telegram prompt nor a
    panel notice: events_loop() in bridge.py skipped offer_confirmation() outright for a `room:` key
    (`if not room:`), the every-room-is-supervised path adopt_rooms() uses for a room with no topic.
    Fixed: offer_confirmation() is now called unconditionally; say_kb()'s existing ROOM_CHAT branch
    already routes such a room through room_say()/conv_target(), which finds a real destination (its
    own auto-created topic, or the panel's one notify chat) and therefore a real tg() call that
    notice_gate() gates on quiet hours exactly as it already does for every other GATE_ROOMS message.
    A NO_MESSAGE sentinel in _PENDING (distinct from a real message_id, since bool is an int subclass
    in Python) stops clear_pending() from trying to edit a Telegram message that was never sent this
    way."
  - "live proof surfaced two further bugs neither of which showed up from reading the code: (1) this
    SDK build's own ActionEvent carries `arguments` as a JSON *string*, not a dict - bridge.py's
    pending_action() and the new room_pending() both assumed a dict and silently returned an empty
    brief; fixed by reading the already-structured `action` dict first and treating `arguments` as a
    string to `json.loads` only as a fallback. (2) the canvas events-search endpoint's `kind__eq`
    filter is a no-op on this build - `limit=1&kind__eq=ActionEvent` returned the newest event of
    *any* kind - so room_pending() now reads a 25-event window and filters client-side, the same
    discipline bridge.py's own fetch_events() caller already used."
  - "the review list's own `execution_status` (item_of()'s `state` classification, and therefore
    reasonBucket/reason_of()) comes from the goal record, which can lag or be entirely absent for a
    room bridge.py has not adopted yet - measured live: the scratch probe read state `gone`,
    execution_status `\"\"`, reason `гілки немає` on /tasks while /dash correctly read
    `waiting_for_confirmation` from the live canvas. Fixed in tasks(): each card/child backfills
    execution_status (and re-derives state) from the same dash_rooms() row already merged in for
    pending_action/pending_risk, before reason_of() reads it."
  - "ACTIVE_ROOM in review-server (\"the states the canvas uses for 'this agent has not stopped'\")
    and dispatch_task()'s own inline copy of the same four states both lacked
    waiting_for_confirmation - a room paused on a decision misclassified as `gone`/`debris` in
    item_of()'s chip and room_lane()'s lane, and dispatch_task() would not have counted it as already
    working in its project. Both fixed; dispatch_task() now reads `if state in ACTIVE_ROOM` instead
    of repeating the tuple. The panel's own /dash JS mirror of ACTIVE_ROOM (used by gateBits()) was
    updated to match."
  - "parity before: live md5s 703eed35 (bridge.py), 9a2ba5ff (review-server), e8557ed0 (panel.js) -
    all three equal to origin/main and to this repo's checkout at the time this task started. Parity
    after (four install rounds, the last three fixing bugs the live proof found): bridge.py
    996fa82e7e053860baed0990325bf938, review-server fcb15e6c7a52ff3c93485078897f7eac, panel.js
    553d238579ab37ae33544f8150229e99 - repo and live host equal on all three, confirmed by a direct
    md5sum on 192.168.1.232 after the last restart."
acceptance: "a room in waiting_for_confirmation shows a clear state, its pending action and risk, and
  two buttons on the /dash room row, the review list's item and its card, and in every grouped
  summary; both buttons reach bridge.py's respond_confirmation() through a panel path and a notice
  fires through the existing gate regardless of whether the room has a Telegram topic; Telegram keeps
  working as a mirror and clears its own prompt when the panel answers; proved live on a harmless
  no-op, not only read from the code."
generated_by: owner
proposed_on: 2026-09-27
---

# A room waiting for confirmation is now visible and answerable in the panel

Telegram was the only place a `waiting_for_confirmation` room could be seen or answered. A room
dispatched purely from the panel - no Telegram topic at all - got neither a prompt nor a notice, and
would have waited forever, silently, exactly as the task's own framing warned.

## What changed

**bridge.py**
- `offer_confirmation()`'s text now carries the room's own `[cid8]` tag, which `notice_links()` on the
  panel matches against known room ids - without it the notice this function's own `tg()` call already
  produced (it is in `GATE_ROOMS`) carried no link back to the room.
- `offer_confirmation()` is now called for every supervised room, not only one with a live Telegram
  topic. `say_kb()`'s existing `ROOM_CHAT` branch already gives an unbound room a safe destination
  (`room_say()` -> `conv_target()` -> its own topic or the panel's notify chat), so this was a one-line
  guard removed plus a `NO_MESSAGE` sentinel so `clear_pending()` does not try to edit a message that
  was never sent as one.
- `binding_key_for(cid)`: a new reverse lookup (any chat/topic binding, or a `room:` supervision entry)
  used to clear a stale Telegram prompt when the panel answers first.
- `take_reviews()` gained a `.confirm.json` branch, parallel to the existing `.decision.json` one:
  calls `respond_confirmation(cid, accept, reason)`, clears whatever Telegram prompt is live, and
  writes the same `reviews/<cid>.decision.result` the panel already polls after a merge/park click.
- `pending_action()`'s brief-extraction bug (see evidence) fixed: prefers the structured `action` dict,
  falls back to parsing `arguments` only if it is a JSON string.

**review-server**
- `room_pending(cid)`: reads the last real ActionEvent (kind filtered client-side - see evidence) and
  returns the action's brief and its risk, cached 15 s.
- `dash_rooms()` carries `pending_action`/`pending_risk`/`pending_unread` per row, computed only for a
  room in `waiting_for_confirmation`.
- `room_verdict()` gained a `confirm` verdict (own sentence, own `VERDICT_ORDER` slot right under
  `failed`); `ROOM_VERDICT_CLASS["confirm"] = "wait"`; `verdictPill()` shows the action and risk.
- `ACTIVE_ROOM` and `dispatch_task()`'s matching inline check, and `ROOM_ALIVE` (room_lane()), all
  gained `waiting_for_confirmation` - see evidence for what was silently misclassified without it.
- `tasks()` backfills `execution_status`/`state` from the live dash row before `reason_of()` reads it
  (see evidence for why the goal record alone is not enough).
- New endpoint `POST /api/confirm` (`{cid, accept, reason}`): writes `<cid>.confirm.json` into
  `REVIEW_DIR`, the same file-queue shape `/api/decide` already uses, and the panel polls the same
  `/api/decide/result` afterwards.
- `/api/dash/room`'s `delete` guard now also refuses on `waiting_for_confirmation` (the in-flight step
  is lost the same way it would be for `running`); the row's own delete button follows the same rule.
- Review item (`cardHtml()`): a `чекає дозволу` tag, the pending action/risk already carried in
  `item.reason`, and дозволити/відхилити buttons, wired with `stopPropagation` so they do not also
  select the row.
- Wide-pane card (`loadCard()`): the same block shown ahead of the card - and even when there is no
  card yet, since a room mid-run has not reached an ending.
- `/dash` room row: the same two buttons in the "відкрити" column.

**panel.js** (shared across all four pages)
- `reasonBucket()` gained an eighth bucket, checked ahead of `running` so a paused-on-a-decision room
  never reads as ordinary activity; `REASON_KEYS` and both language dictionaries updated
  (`bkt_waitConfirm` / "чекає дозволу").
- Shared button/dialog strings (`roomConfirmYes`, `roomConfirmNo`, the two `ask()` prompts, the reason
  prompt, `roomConfirmRisk`) live here once, used by both the review page and /dash rather than
  duplicated per page.

## What is not done

- The `/tasks` tree page (docs/TASKS file browser) gets the grouped-summary bucket for free through
  the shared `reasonBucket()`, but no per-row accept/reject buttons - it was not named as one of the
  three required surfaces and was left alone.
- `rig-autodispatch`'s `BUSY_STATES` has the identical gap `ACTIVE_ROOM` had and was explicitly
  off-limits for this change (another agent owns it) - filed as
  `docs/TASKS/proposed/rig-autodispatch-2026-09-27-busy-states-does-not-count-a-room-waiting-for-confirmation.md`.
- The Telegram side deliberately shows no interactive keyboard for an unbound room's notice (there is
  no stable chat/topic to attach `c:yes`/`c:no` callback data to that would resolve back to the right
  conversation) - answering such a room is panel-only, or `/yes` `/no` by id. This is a design choice,
  not a gap: bound rooms keep their keyboard exactly as before.
- `_PENDING`'s Telegram-prompt dedup is in-memory and resets on a bridge restart, same as before this
  change - a restart mid-confirmation can re-send one Telegram prompt; it cannot silently drop one.
- This change does not touch `devtools-stacks/litellm/*` or any gateway file, so nothing needs porting
  to `free-llm-core`.

## Proof

Screenshots in `docs/TASKS/evidence/rig-bridge-2026-09-27-a-room-waiting-for-confirmation-is-telegram-only/`:
`01-review-page-waiting-for-confirmation.png` (review list item + card), `02-dash-room-row-waiting-for-confirmation.png`
(the /dash row before), `03-dash-room-after-reject-idle.png` (the same row after rejecting from the
panel, back to `idle`). The scratch conversation was created directly against the canvas API (armed
with the rig's own `ConfirmRisky`/HIGH policy via `start_conversation()`, run through `docker exec` on
`oh-telegram` so the exact production create-path applied, `no_topic=True` so it touched no shared
bridge state file), driven to `waiting_for_confirmation` with a harmless no-op, answered from the
panel, and deleted afterwards (`DELETE` through the panel's own `/api/dash/room` `delete` action,
confirmed gone with a direct canvas API read).
