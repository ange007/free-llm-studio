---
id: rig-canvas-2026-09-21-two-hook-guards-pool-every-rooms-state-into-one-file
project: free-llm
source: measurement
severity: minor
evidence:
  - "A `pre_tool_use` payload was captured from a real run on 2026-09-21 (disposable project
    `hookguard-probe`, room `7a12e0da`) by a hook that recorded and refused nothing. Its keys are:
    `event_type`, `tool_name`, `tool_input`, `tool_response`, `message`, `session_id`, `working_dir`,
    `metadata`. There is no `conversation_id`."
  - "`dedupe-reads.py` reads `event.get(\"conversation_id\") or event.get(\"conversation\") or
    \"session\"`, and `big-read-guard.py` reads `event.get(\"conversation_id\") or \"session\"`. Both
    therefore always take the literal fallback."
  - "Visible on disk, and the reason this was noticed: `/root/.openhands-canvas/hooks-state/` holds two
    files - `session.json` and `dbguard-7.json`. One `session.json`, for every conversation this rig has
    ever run."
  - "So the per-conversation counters those guards are built on are global: `MAX_REFUSALS = 300` in
    `dedupe-reads.py` is a lifetime budget shared by all rooms, and `MAX_REFUSALS = 10` in
    `big-read-guard.py` likewise - after ten big reads *in the history of the rig*, that guard stops
    refusing anything, for anybody, permanently."
  - "The per-path read counts are pooled the same way. A file read twice by one room and once by another
    is refused to the third, and the refusal text names a `step` number belonging to a different
    conversation."
acceptance: "`hooks-state/` holds one file per conversation, named after the room, and a fresh room's
  first oversized read is refused regardless of what any earlier room did. Proven by starting two
  disposable conversations, reading the same large file in each, and showing two state files with
  independent counters."
generated_by: measurement
proposed_on: 2026-09-21
---

# Two guards think they keep state per conversation and keep one file for the rig

`dedupe-reads.py` and `big-read-guard.py` are both written around a per-conversation budget, and both
explain in their docstrings why the budget matters: a guard that can wedge an agent is worse than the
problem it solves, so each stops refusing after N times *in a conversation*. Neither has ever had a
conversation id to key that on.

The field is called `session_id`. It is in every event, and it carries exactly the conversation uuid —
`7a12e0da-bb46-4124-addd-e4bce6548226` in the capture above, which is the room's own id. The fix is one
word in each file, plus whatever should happen to the existing pooled `session.json`.

The consequence is not dramatic, which is why it has survived: both guards fail *open*, so the symptom
is guards that quietly stop guarding rather than an agent that cannot work. `big-read-guard` in
particular has almost certainly been inert for a long time — ten refusals is a single afternoon.

Worth checking while in there: `dedupe-reads.py`'s relief valve is per path and `big-read-guard.py`'s
cap is per conversation; once the keys are real, the second is worth re-measuring rather than assuming
ten is still the right number.

Found while building the shared-checkout write guard
(`rig-canvas-2026-09-21-a-room-wrote-its-changes-into-the-shared-checkout-as-well-as-its-own-tree`),
which needed the payload shape and so dumped it.

## Done 2026-09-21

Fixed the same day, on request. `session_id` now goes first in both files' lookup (`conversation_id` and
`conversation` kept as fallbacks in case the SDK ever adds them; `"session"` as the absolute last resort).

Proven live rather than reasoned about: a synthetic room with a fresh `session_id` read the same
over-threshold file through both `dedupe-reads.py` and `big-read-guard.py` moments after another synthetic
room had already exhausted its own counters on the exact same path - the second room's calls allowed then
refused starting from zero (`allow, allow, deny`), not inheriting the first room's state. Two independent
state files appeared in `hooks-state/`, named after each room's real id, with independent `count`/`refused`
values confirmed by reading the JSON back.

The old pooled `hooks-state/session.json` was retired (renamed to `session.json.retired-pooled-2026-09-21`,
not deleted) since nothing writes to the literal key `"session"` under normal operation any more.

**Not done**: the "worth checking" note above, re-measuring whether `big-read-guard.py`'s `MAX_REFUSALS =
10` is still the right number now that it is a genuine per-conversation ceiling rather than a rig-lifetime
one. Left as-is - changing a number that was deliberately chosen deserves its own measurement, not a
guess made while fixing an unrelated key bug.
