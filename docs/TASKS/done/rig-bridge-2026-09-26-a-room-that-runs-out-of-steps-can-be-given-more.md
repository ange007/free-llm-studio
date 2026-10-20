---
id: rig-bridge-2026-09-26-a-room-that-runs-out-of-steps-can-be-given-more
project: free-llm
source: owner
severity: important
evidence:
  - "Room af4b7d15 (pie-js-12) stopped on 2026-09-24 05:21 UTC with fail_code MaxIterationsReached
    ('Agent reached maximum iterations limit (300).', fail_kind agent_action, fail_retryable False,
    fail_action none, 292 calls)."
  - "rig-autodispatch treats an `error` room as holding its project for a machine (TROUBLED_STATES). From
    then until 2026-09-26 every run logged 'components/pie-js 12 task(s) skipped: room af4b7d15 there ended
    in error and nothing has resolved it yet'. No notice reached the owner in those two days, and neither
    the panel nor the card offered a way forward: the row has no card record, and fail_action is `none`."
  - "The canvas persists `max_iterations` per conversation. room-outcome-audit:397 confirms
    `max_iteration_per_run` equals it, so a new user message starts a new run with a fresh count."
acceptance: "a room that stops on MaxIterationsReached:
  - raises one notice (category rooms, obeys quiet hours) that names the room, its task, its calls and
    what it did last;
  - shows a panel row and card with three actions: 'continue +N steps' (default 150, owner-chosen),
    'hand the task back to the queue' (room deleted, branch kept) and 'delete';
  - on 'continue', gets a message telling the agent to finish from where it stopped, and reaches `running`
    again with its project still held;
  - releases its project lock on either of the other two actions, so autodispatch goes on with the next
    task in the same run;
  - proven on a real room: af4b7d15 continued, or requeued, from the panel."
generated_by: owner
proposed_on: 2026-09-26
---

# A room that runs out of steps can be given more

## Why it happened
A step limit is a guard against a loop. Here it turned into a silent lock on the project: the room's end
state was `error`, which autodispatch correctly refuses to guess about, and nobody was told.

## What changes
1. **Recognise it.** `MaxIterationsReached` is its own ending, not a generic error. The room is shown as
   *out of steps*, with its calls and its branch head.
2. **Tell the owner.** One notice per room, through the panel's notices inbox (Telegram mirrors it only
   if it is on).
3. **Offer a way forward**, in the panel first (card and room row):
   - **continue +N steps**: send the conversation a continuation message that raises its budget, if the
     canvas API allows setting `max_iterations`. Otherwise it relies on a new run having a fresh count,
     which must be measured.
   - **back to the queue**;
   - **delete**.
4. **Prevent the silent part.** A room left out of steps for longer than a set time (default 6 h) is
   named in autodispatch's own notice. It is not decided automatically.

## Out of scope
Changing the default of 300. The limit is doing its job; what was missing was the way out.

## Closed 2026-10-11

Fixed by 6045abd2 (archive) ('a room that runs out of steps can be continued, requeued or deleted'): the panel offers continue +N steps, back to the queue and delete (review-panel/pages/dash.html lines 339 and 1265, POST /api/dash/room action continue); rigcore/panel/states.py:102 and rigcore/handover.py:134 handle MaxIterationsReached.
