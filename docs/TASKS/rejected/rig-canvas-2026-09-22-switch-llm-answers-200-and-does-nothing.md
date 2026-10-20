---
id: rig-canvas-2026-09-22-switch-llm-answers-200-and-does-nothing
title: switch_llm answers 200 on an errored room and does not take
severity: major
area: rig/canvas
status: proposed
opened: 2026-09-22
---

## What was measured

`POST /api/conversations/<cid>/switch_llm` returns **200 OK** when called on a room in `error`,
and the room's model is **unchanged** afterwards. Measured three times, on three separate
disposable rooms, while fixing `rig-bridge-2026-09-21-a-room-dies-permanently-on-the-first-proxymodelnotfounderror`.

The 200 is the whole problem. A caller has no way to tell a re-lane that happened from one that
did not, so every caller that trusts the status code believes it succeeded.

## Why it matters beyond the cosmetic

`bridge.py::recover_conversation()` has a **quota branch** that responds to a rate-limited or
exhausted lane by switching the room onto a different one and resuming. That branch calls
`switch_llm` and reads its status. If the call does not take, the branch:

1. reports a successful re-lane,
2. resumes the room on the *same* exhausted lane,
3. and consumes one of `RECOVERY_LIMIT = 4` attempts doing it.

So a quota event burns the recovery budget four times against a lane that was never changed,
and then the room dies with a message saying it had been moved.

The lane-missing path added in `b6a387a` (archive: «fix: a missing lane is waited out, and a forgotten room's record is…») does **not** depend on `switch_llm` — it waits for the
original lane to come back instead — so that fix is unaffected. This is specifically the older
quota branch.

## What is not yet known

- Whether `switch_llm` takes on a room in `running` / `paused` / `idle` and fails only in `error`.
  Only the `error` case was measured. This is the first thing to establish, because it decides
  whether the fix is "call it earlier" or "do not trust it at all".
- Whether the change is dropped at write time or is written and then overwritten when the errored
  room's state is rehydrated.
- Whether `agent_settings` / `PATCH /api/conversations/{id}` reaches the same field by another
  route that does take.

## Acceptance

- A statement, backed by a run on each status, of when `switch_llm` takes and when it does not.
- Either the call is moved to a point where it demonstrably takes, or the quota branch stops
  relying on it and the misleading "moved to lane X" message stops being sent.
- A room whose lane is quota-exhausted is shown, live, ending up on a different lane than it
  started on — or, if that proves impossible, the branch is removed rather than left lying.

## Provenance

Found during the bridge lane-wait work, 2026-09-22. Not fixed there: the defect is in the canvas,
not in `bridge.py`, and the file's owner was working in it at the time.

## Note, 2026-09-27 (agent pass) - not moved to done

The canvas itself was not touched (out of scope per this pass's brief - "other agents own it"). What
changed is on the `bridge.py` side of the acceptance: "the quota branch stops relying on it and the
misleading message stops being sent."

`recover_conversation`'s quota branch (`bridge.py`) now calls a new `switch_and_verify(cid, name)`
instead of calling `switch_profile` and trusting the response: it reads `conversation_model(cid)` back
after the call (one retry) and only returns success once the model actually changed. If it did not take,
`recover_conversation` returns False without incrementing `recovery_budget` and without saying "moved to
lane X" - so a quota event against an unresponsive switch no longer burns the recovery budget on a
no-op, and the message users would have been misled by is not sent. This answers the acceptance's
second bullet for the one caller this task named (`recover_conversation`'s quota branch); `switch_llm`
itself is unchanged, so anything else in the canvas calling it directly still gets the bare 200.

Still open from "what is not yet known": whether `switch_llm` takes cleanly on `running`/`paused`/
`idle` (only `error` was measured before this note) was not re-measured live either - `switch_and_verify`
verifies unconditionally regardless of status, which costs one extra read in the case it already took,
and correctly catches the case it did not, in either state. Whether the canvas drops the change at
write time or overwrites it on rehydration, and whether `agent_settings`/`PATCH /api/conversations/{id}`
reaches the same field by a route that does take, are both still unanswered - no canvas-side
investigation was done this pass, consistent with the "canvas is off-limits" instruction.

**Proof:** a local replay (see the note on `rig-bridge-2026-09-27-a-refusal-streak-keeps-retrying-the-
same-model.md`) fed `recover_conversation` a fake `switch_profile` that never changes the model (the
measured bug, reproduced deliberately) and confirmed it reports failure and spends no recovery attempt;
then a fake `switch_profile` that does change it, confirming success is reported and exactly one
attempt is spent. This is a synthetic stand-in for the canvas's own behaviour, not a run against the
real canvas - no host access was available this session (see the sibling task's note for why). Left in
`proposed/`: the acceptance's own live check ("a room whose lane is quota-exhausted is shown, live,
ending up on a different lane") was not performed.

## Closed 2026-10-13 (triage): merged into rig-bridge-2026-10-04-escalation-to-strong-never-fires-and-would-not-help

Every requirement and acceptance item was carried to the target under `## Merged from rig-canvas-2026-09-22-switch-llm-answers-200-and-does-nothing.md (2026-10-13)`.
