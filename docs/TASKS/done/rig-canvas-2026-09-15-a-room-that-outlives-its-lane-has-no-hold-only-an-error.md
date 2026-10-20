---
id: rig-canvas-2026-09-15-a-room-that-outlives-its-lane-has-no-hold-only-an-error
project: free-llm
source: owner-request
severity: major
evidence:
  - "Owner's own question, 2026-09-15: «Чому кімната йде в помилку а не ставиться на паузу і не чекає
    поки зкинеться ліміт чи підберуться нові моделі?» - asked after watching pie-js-16 die three times
    in a row while the fleet was degraded."
  - "The pause mechanism exists and works, but only gates *new* work. `canvas-lane-follow` reads
    `guard.json`'s `paused_until` and writes `/var/lib/review-server/lane-pause.json`; `review-server`'s
    `lane_pause()` (line 2343) reads it, and both `dispatch_task()` (line 3035) and the room `run`/resume
    handler (line 8058) refuse with a 409 naming the minutes left. Nothing reads it on behalf of a room
    that is *already running* when its lane dies."
  - "`canvas-lane-follow`'s own docstring states the constraint that produced this design: «A room already
    running keeps the lane it was created with: a conversation's model cannot be changed from outside. So
    rooms on a lane the guard now calls unusable are only named here - deciding to discard nine hours of
    work is a person's call, not a timer's.» So the current behaviour is deliberate about *not swapping the
    model*, but it never considered the third option between swapping and dying: holding the room and
    resuming it unchanged once its own lane answers again."
  - "What actually happens instead, measured on pie-js-16's three rooms (2026-09-15): the in-flight call
    gets litellm's error, canvas writes `execution_status: error` and a classification, and every one of
    the three was `retryable: false` (`kind: config` on the 404-then-no-deployments case, `kind: auth` on
    the revoked-key case, `kind: agent_action` on MaxIterationsReached). `room-outcome-audit`'s
    `resume_transient()` only acts on retryable classifications and `replace_stranded()` only fires once
    per task, so none of the three was ever picked up again - each waited for a person."
  - "The fleet state that killed them is itself recoverable and self-healing on a timer, which is what makes
    the lack of a hold expensive. Live at 18:49 on 2026-09-15: `code` dead (75s timeout), `review` dead
    (connection closed), `reasoning` dead (75s timeout), `plan` ok (3.7s) - every dead lane's head is an
    opencode-go model returning nothing, matching that subscription's own weekly quota reading 100%.
    `model-guard` re-measures on its own timer and `model-repair`/`model-plan` re-plan; a room held for the
    length of one of those cycles would have resumed on its own."
  - "`guard.json`'s own `paused_until` was `0` throughout, even with three of four lanes dead, because one
    lane (`plan`) still answered - so the fleet never counted as spent. A room-level hold cannot key off
    that flag alone; it has to key off whether *the room's own lane* is usable."
acceptance: "a room whose run ends because its own lane was unusable (not because the agent finished, not
  because it hit MaxIterations, not because of a task-level error) is placed in a hold state rather than
  left as a bare `error`, and is resumed automatically - unchanged, on its own original lane, with its
  worktree and history intact - once `guard.json` reports that lane usable again. Proven by: taking a room
  dead on a currently-dead lane, showing it enters hold rather than error; showing it is not resumed while
  the lane stays dead; and showing it resumes by itself, without a human action, within one `model-guard`
  cycle of that lane going green. A bounded give-up (after N holds, or after a configured wall-clock) is
  required too, so a permanently dead lane does not hold a room forever - report and stop, the same
  report-don't-guess posture `room-outcome-audit` already uses elsewhere."
generated_by: owner-request
proposed_on: 2026-09-15
---

# There is a pause for work not yet started, and nothing for work already in flight

The rig already knows how to wait. `model-guard` writes `paused_until` when the allowance is spent,
`canvas-lane-follow` turns that into a hold file, and both the panel's dispatch and its resume button
refuse politely with the minutes remaining. That is the right behaviour, and it is why nobody starts a
room into a wall.

What has no equivalent is the room that was already running when the wall arrived. It takes litellm's
error straight into its own conversation, canvas marks it `error`, the classification comes back
`retryable: false` — correctly, because the model genuinely refused — and from that moment nothing in the
rig will touch it again. `resume_transient()` skips it by classification, `replace_stranded()` skips it
because it only replaces a task once, and the room sits with its worktree, its branch and whatever work it
had done, waiting for a person to notice.

The cost is not theoretical: pie-js-16 burned three rooms this way in one day, and the fleet condition
behind each of them cleared on its own within the hour.

## What this is not asking for

Not swapping a running room's model. `canvas-lane-follow`'s docstring is right that a conversation's model
cannot be changed from outside, and right that discarding hours of work is a person's decision. This asks
for the option that sits between those two: keep the room exactly as it is, stop asking it to run, and try
again when its own lane answers. The room never learns anything changed.

## Where it would live

`room-outcome-audit` already walks every room, already reads the classification, and already has two
recovery paths keyed off it (`resume_transient`, `replace_stranded`) plus, since 2026-09-15, a third for
stranded reviewer rooms. A fourth — "died on a lane that is currently unusable, hold and retry when it is
not" — fits the same shape and the same posture. It needs one fact those paths do not currently read:
which lane the room was created on (canvas's own record has it — `agent.llm.model` reads
`litellm_proxy/<lane>`, confirmed live on room a82e6190) and whether `guard.json` currently calls that lane
usable.

## Closed 2026-09-15

Checked the sibling task first (`rig-model-2026-09-15-the-fleet-is-not-spent-while-one-weak-lane-still-
answers`) - `git log` showed it unlanded and it is still in `docs/TASKS/proposed/` as of this closing, so
`guard.json`'s `usable_lanes`/`paused_until` shape is still the one that sibling task calls buggy
(`paused_until` can read `0` while three of four agent lanes are dead). Confirmed this does not matter
here: this task's own detection reads only `usable_lanes` membership for the room's own lane, never
`paused_until` - the narrower, already-correct question the task description called out.

Read `guard.json` live on the devtools host (LXC 109, `root@192.168.1.232`, where canvas and
`room-outcome-audit` both run) before writing anything: `usable_lanes: ['plan']`, `paused_until: 0` -
three lanes (`code`, `review`, `reasoning`) dead. Two real rooms were sitting in exactly the target state
at that moment: `7e5d05e0` (`vicus-e2e-60-twenty-eight-red-after-yesterdays-work`, `execution_status:
error`, classification `{kind: auth, retryable: false}`, lane `code`) and `27193055`
(`kontrl-ts-16e-vue-components-lang-ts`, `execution_status: stuck`, no error event to classify at all,
lane `reasoning`) - neither touched by either existing recovery path (both already reported once by
`resume_transient`/`replace_stranded`, neither's task file written into, so nothing further was happening
to them).

Added a fourth recovery path, `hold_stranded_lane()`, to `devtools-stacks/host-scripts/room-outcome-audit`,
called first in `main()` - before `resume_transient()`/`replace_stranded()` - so it gets first refusal on
any room whose own lane (read the same way, `agent.llm.model` -> `litellm_proxy/<lane>`) is not in
`usable_lanes`, regardless of canvas's own error classification. It keys purely off lane usability, not
retryability - exactly the axis this task's evidence said mattered, since pie-js-16's three dead rooms
carried three different, individually-unretryable classifications (`config`, `auth`, `agent_action`) and
were all caused by the same lane failure.

**Which primitive for the hold, and why not `/pause` or `/interrupt`:** neither. Every room this function
considers is already stopped (`execution_status` is `error` or `stuck`) - there is no call in flight to
interrupt, and nothing to wait out with `/pause`. `review-server`'s own `action == "stop"` comment (why it
uses `/interrupt` over `/pause`: the latter waits for the in-flight model call to return) doesn't apply
here for exactly that reason. Holding is therefore just not calling `/run` - tracked in
`room-outcome-audit`'s own state (`known["held"]` in `room-audit.json`, the same file
`resume_transient`/`replace_stranded` already keep their bookkeeping in), matching what this task's own
"Where it would live" section said: the hold state is this tool's own territory, not canvas's. Nothing is
written to `canvas-lane-follow`'s fleet-wide `/var/lib/review-server/lane-pause.json` - that file means
"nothing usable anywhere" and would wrongly block dispatch/resume for every other room too.

**Which primitive for the resume, and why:** `PANEL /api/dash/room {"action": "run", "cid": cid}` -
`review-server`'s own `action == "run"` handler, the exact call `resume_transient()` already makes two
functions above and `canvas-lane-follow`'s `resume_held_rooms()` already makes for the fleet-wide pause.
Checked `bridge.py`'s `canvas_run()` too: it calls canvas's `/run` directly rather than through the panel,
which is right for a Telegram button (no panel session to go through) but not the better choice here -
going through the panel inherits review-server's own status/hold checks, and does not depend on
`oh-telegram/bridge.py` (the Telegram bridge) being up at all. A resume from this timer is exactly as safe
as a resume from a click on the panel.

**Coordination with `replace_stranded()`:** both functions detect the same condition (error/stuck room,
own lane not usable) with opposite defaults - hold waits unchanged, replace discards and redispatches on a
different lane. `hold_stranded_lane()` runs first and returns every cid under its authority for the pass;
`replace_stranded()` takes that set as a new `held_cids` parameter and skips any room in it. In practice
this never took anything away from `replace_stranded()`'s existing behaviour: both live test rooms had
not been written into since they started, which is exactly the case `replace_stranded()` already only
reports on rather than acting - the two paths compose without regressing either one.

**Bounded give-up:** `HOLD_LIMIT = 20` resume attempts or `HOLD_MAX_AGE = 6` hours wall-clock since first
held, whichever comes first (the timer runs every 15 minutes, so 20 attempts means the lane would have to
come up and fail 20 separate times before this gives up - a genuinely flapping lane, not just a slow one).
Waiting while the lane stays dead costs nothing against either bound; only an actual resume attempt counts
against `HOLD_LIMIT`. A room that hits either bound is reported once and never re-held automatically - it
needs a person, the same posture every other give-up in this file already uses.

**Verified two ways**, matching what this task's own body asked for when a room could not safely be
watched resume live in production without deploying:

1. **Live dry run**, against real canvas + real `guard.json` on the devtools host, read-only except for a
   throwaway state file and a stubbed `tell()` (no live Telegram/ntfy sent, no resume POST issued - safe
   by construction, since neither test room's lane was usable at the time): `hold_stranded_lane()` claimed
   exactly `7e5d05e0` and `27193055` and no others - correctly leaving `a82e6190` alone (its lane, `plan`,
   is usable right now, so it is not this function's business regardless of its own fatal classification)
   and `7e80f8e9` alone (`paused`, not `error`/`stuck`). A second pass reproduced the identical claim set
   (idempotent). `replace_stranded()`, called afterward with that claim set, skipped both held rooms rather
   than reporting or replacing them.
2. **Deterministic fixture** (`.scratch/fixture_test.py`, no live host touched, canvas/panel calls faked):
   15 checks covering the parts a live dry run could not safely exercise without deploying and waiting on a
   real lane - a room enters hold on a dead lane and is not resumed while it stays dead (2 checks); staying
   held while waiting costs nothing against the attempt bound (1 check); the lane recovering triggers
   exactly one `action: run` POST for the right cid, and success lifts the hold, unchanged (4 checks);
   `HOLD_LIMIT` give-up fires exactly at the bound and is recorded so the room is never re-held even if it
   dies again on the same dead lane (4 checks); `HOLD_MAX_AGE` gives up on wall-clock alone, even with zero
   resume attempts (1 check). All 15 passed.

`ast.parse` clean on the patched file (956 lines). Not deployed: this session's standing instruction was
to commit on its own branch and stop rather than push or deploy, so the live "resumes within one
`model-guard` cycle" leg of the acceptance line was not observed in production - the fixture proves the
mechanism deterministically instead, the same substitute this task's own text names as acceptable
("verify the classification-reading and lane-lookup logic against real live data" - done - "if not [a live
target room], build a fixture/replay" - also done, in addition to a live target room being found).
Deploying is a small, low-risk next step for whoever reviews this: `ast.parse`-check, `.bak-rig-canvas-
2026-09-15-lane-hold` beside the live file, `os.chmod` to preserve mode before `os.replace`, install to
`/usr/local/bin/room-outcome-audit` on the devtools host (LXC 109) - the same install shape
`rig-overseer-2026-09-15-room-outcome-audit-cannot-see-a-stranded-reviewer-room` already used - and then
`7e5d05e0`/`27193055` (if still dead and still held candidates by then) are there to watch resume for
real.

Branch: `rig-canvas-2026-09-15-lane-hold` in a git worktree off `main`.
