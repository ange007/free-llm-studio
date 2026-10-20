---
id: rig-canvas-2026-09-16-plan-make-a-large-refactor-survivable
project: free-llm
source: owner-request
severity: major
depends_on:
  - rig-canvas-2026-09-16-a-room-can-run-13-hours-and-315-calls-with-no-commit-and-nothing-notices
evidence:
  - "**The one-sentence root cause, proven in code:** every loop guard this rig has keys on *repetition*,
    none keys on *lack of progress*. `repeated_action()` (`bridge.py:4850`) returns a loop only when the
    last three `ActionEvent` summaries are byte-identical (`lines[-need:].count(last) >= need`, `need=3`).
    A model reading different ranges of the same file, or running different greps, produces a different
    summary string every call and never trips it. The whole nudge ladder - `stuck_recover()`
    (`:6284`) → `loop_advice()` (`:6238`) - sits behind that gate, and behind a canvas `status` of
    `stuck`/`error` (`:6386`). A room that is `running`, healthy, and simply not converging never reaches
    any of it."
  - "**Calibration data from the real failure** (room `a82e6190`, task `pie-js-16`, measured 2026-09-16):
    315 calls, 741 events, 49211 s (13.7 h), **0 commits on its branch**, 19,800,865 prompt tokens of
    which 17,780,342 were cache reads, 96,378 completion tokens, `$0.003184` spent against a `$2.00`
    budget. Every one of those numbers was already readable while it ran."
  - "**Almost everything needed is already built and in-process.** `branch_is_empty(cid, projects,
    branch)` (`bridge.py:9541`) answers 'has this room committed anything yet' and is currently called
    only at end-of-room cleanup (`:9570`) and merge-ask (`:11718`), never while a room is alive.
    `conversation_cost(cid)` (used at `:6377`) already returns per-conversation cost and prompt tokens.
    `start_conversation()` already accepts `max_iterations` (`:2406`) and three call classes already use
    it - `REVIEW_ITERATIONS=80` (`:10177`), `CONFLICT_ITERATIONS=100` (`:11148`),
    `GOAL_ITERATIONS=200` (`:7604`) - while the ordinary task path (`:5451`) passes nothing, so it runs
    unbounded. `stuck_recover()` already implements a two-attempts-then-tell-the-human ladder with its own
    de-duplication window (`STUCK_WINDOW=900`). `room-outcome-audit`'s `hold_stranded_lane()` already
    implements bounded hold-and-retry (`HOLD_LIMIT=20`, `HOLD_MAX_AGE=6h`)."
  - "**Canvas's own `condense` endpoint is available and unused.** The native-capability audit already
    recorded `POST /api/conversations/{id}/condense` (forced context condensation) among the mechanisms
    this rig re-implemented by hand or does not use at all. 17.8M of 19.8M prompt tokens being cache
    reads is precisely the condition it exists for."
  - "**The contrast that shows the human-side fix works.** The 13.7 h room had to *derive* the six-module
    split from a 4985-line file inside its own context budget. The retry was handed the finished split
    table (which module takes which methods, and the evidence each grouping is already a unit) straight
    out of the task file, and started executing immediately. Same task, same file, same rig - the
    difference was whether the decomposition already existed in writing before dispatch."
acceptance: "A task of this class - one file, thousands of lines, a split that touches all of it -
  completes through the normal room pipeline without a human noticing it has stalled. Concretely: a room
  that has made no commit by the first threshold gets told so, in its own conversation, with the numbers;
  one that still has none by the second gets its context condensed and is told again; one that still has
  none by the third is stopped and surfaced to the operator with all three numbers in the notice, instead
  of running to 315 calls. And no ordinary task room can run unbounded regardless of whether that ladder
  fires. Proven by replaying this exact scenario - a task against a deliberately oversized single file -
  and showing the first rung fires within tens of calls rather than hundreds, that a room which *is*
  making commits is never nudged, and that a room stopped at the third rung leaves a notice a person can
  act on without opening the canvas."
generated_by: owner-request
proposed_on: 2026-09-16
---

# Making a large refactor survivable: what to build, in what order, and why

The diagnosis is in the companion file. This is the plan.

## The idea the whole plan rests on

**A commit is the agent's memory across a context compaction.** That is the real lesson from the two
attempts at `pie-js-16`, not "the model was bad". The failed room held everything it had learned inside a
context window that kept being re-read and eventually condensed away - so each compaction destroyed work
that existed nowhere else, and it started again, at a cost of about 60,000 prompt tokens per call. The
retry was told to commit after each module. A committed module survives anything: compaction, a lane
dying, the room being stopped, even the model being swapped.

So the nudge this rig is missing is not a scolding for being slow. It is an instruction to create the
recovery points that let a long task survive its own context limits. Everything below follows from that.

## Phase 1 - the backstop nothing can slip past (smallest, do first)

Ordinary task dispatch passes no `max_iterations`, so a room can run forever. Give it one.

* Add `TASK_ITERATIONS` next to the three constants that already exist, and pass it at `bridge.py:5451`
  (and any other ordinary-task dispatch site found by grepping `start_conversation(` - there are seven
  call sites, four of which already pass a bound).
* **Size it by argument, not by copying.** A review pass is uniform; ordinary tasks are not. The measured
  failure ran 315 calls. `GOAL_ITERATIONS` is 200 and is the closest analogue in spirit (an open-ended
  objective rather than a bounded question). Starting at 200 would have cut this failure by a third at
  worst - but the point of Phase 1 is not to catch this failure well, it is to make *unbounded*
  impossible. Phases 2-3 catch it well.
* **Risk to weigh honestly:** a ceiling that is too low starves a genuinely large task. That is why this
  is a backstop, set generously, and not the primary mechanism. If a task legitimately needs more, that
  should be an explicit, per-task decision (see Phase 4), not the default.

**Verification:** dispatch a trivial task with `TASK_ITERATIONS` temporarily set to a tiny number, confirm
the room stops at it and says so.

## Phase 2 - notice "no commits yet" while the room is alive

This is the mechanism that actually addresses the measured failure.

* In the poll loop that already computes status per conversation, once a room crosses a **call threshold**,
  call the `branch_is_empty()` that already exists. Do not call it every cycle - it shells out to git per
  project; gate it behind a cheap counter first (`calls`, already available, or `conversation_cost()`'s
  prompt-token total, also already available).
* **Three rungs, reusing `stuck_recover()`'s existing shape** (two automatic attempts, then the human),
  with its `STUCK_WINDOW` de-duplication so a room is not nudged repeatedly for the same stall:
  1. **First rung - tell it, with the numbers.** "N calls, 0 commits. Commit what you have now, even
     partial - a commit is what survives a context compaction. Then continue." A nudge is cheap and
     harmless if the room is legitimately still exploring, which is exactly why the first rung must be a
     nudge and not a stop.
  2. **Second rung - condense, then tell it again.** Call canvas's own
     `POST /api/conversations/{id}/condense` before the second nudge. This attacks the mechanism (a context
     so full of re-read file content that there is no room left to reason), not just the symptom. This is
     also the first use of `condense` in this rig, so it needs its own small proving: confirm the
     conversation survives it and keeps working.
  3. **Third rung - stop it and surface it.** Stop the room, notice to the operator carrying all three
     numbers (calls, tokens, elapsed) and the fact that the branch is empty. This is the outcome the
     operator got tonight - thirteen hours late and only because they asked.
* **The one thing that must not happen:** a room that *is* committing must never be nudged. The check is
  "is the branch still empty", not "is the branch smaller than I expected". A room with one commit and a
  long gap is a different question and explicitly out of scope here.

**Thresholds, calibrated against the real numbers rather than guessed.** The failure was 315 calls. A first
rung in the range of 40-60 calls catches it roughly six times earlier while leaving room for legitimate
exploration - a room reading its way into an unfamiliar codebase before the first commit is normal, a room
doing it for sixty calls is not. Second rung at roughly double the first, third at roughly triple. These
are starting points to be tuned against the first few real runs, and the tuning matters less than the
existence of the ladder.

**Verification:** replay the scenario (a task pointed at a deliberately oversized file), confirm rung one
fires in tens of calls; separately, run a normal small task that commits early and confirm it is never
nudged.

## Phase 3 - make the stall visible where the operator already looks

The panel learned tonight to distinguish a *held* room from an abandoned one
(`rig-panel-85`). The same treatment applies here: a room that has been nudged for making no progress
should say so on the card - which rung it is on, how many calls, how long - rather than looking identical
to a room that is working fine. The data is the same data Phase 2 already computes; this is only forwarding
and rendering, and follows the pattern `rig-panel-85` established.

## Phase 4 - the half that is not code

The measured difference between the failed attempt and the retry was **a plan existing in writing before
dispatch**. That is a task-authoring discipline, and it is cheaper than any of the above:

* For a task whose size is known in advance - and `pie-js-16`'s own task file carried the measurement
  (4985 lines, 270 members, six identified collaborators) *before* either attempt - the decomposition
  belongs in the task file, done once, by whoever writes the task. An agent that is handed the split
  executes; an agent that must derive it spends its context budget on discovery and has none left for the
  work.
* A task that touches one file above some size should carry either a decomposition or an explicit note
  that deriving one is part of the job and the budget allows for it. The task file for `pie-js-16` already
  demonstrates what good looks like here - including its own ordering note ("not while another agent is
  inside the file... one pass with nothing else in it"), which was correct and which nothing enforced.
* **Enforcement is optional and probably not worth it.** A check that refuses to dispatch a task touching
  a >2000-line file without a decomposition section would be easy to write and easy to resent. Prefer the
  convention, and let Phase 2 catch the cases where it was not followed.

## Order, and what each phase is worth on its own

Phase 1 alone converts an unbounded failure into a bounded one - necessary, not sufficient. Phase 2 is the
one that actually recovers the work, and is worth the most; it depends on nothing in Phase 1 and could be
built first if preferred, though the backstop is cheaper and reduces the blast radius while Phase 2 is
being tuned. Phase 3 is small and cosmetic-but-useful, and should wait until Phase 2's data exists. Phase 4
costs nothing to adopt today and would have prevented the whole incident.

## What not to do

* **Do not use the dollar budget as the circuit breaker.** The room spent $0.003 of $2.00 while burning
  19.8M tokens. Cost stops meaning anything on a near-free route, and this rig has several.
* **Do not lower `repeated_action`'s `need=3` or loosen its identical-match rule** to try to catch this.
  It is correct at what it does; the failure was not repetition and making a repetition detector fuzzier
  would produce false nudges at working rooms without catching this class at all.
* **Do not make the first rung a stop.** A room legitimately exploring before its first commit is normal.
  The cost of a wrong nudge is one message; the cost of a wrong stop is lost work.

## Correction, found 2026-09-16 while dispatching the retry's follow-on tasks - Phase 1 needs re-scoping

The claim above that ordinary dispatch is *unbounded* is wrong and this file said so without checking the
live room. Read directly off the now-deleted `a82e6190` conversation and its freshly-dispatched successor
(`895df49c`, same project, same dispatch path): **`max_iterations: 300` is already present on every room**,
ordinary task or not. It is not something `bridge.py` sets per call - `start_conversation()`'s own code only
adds the field to the request when the caller passes a truthy value, and the failed room's dispatch did not
- so `300` is canvas's own platform default, applied silently when the field is absent. Phase 1 as written
(add a `TASK_ITERATIONS` constant because there is supposedly no ceiling at all) is solving a problem that
does not exist in that form.

**What actually needs explaining, and is not yet confirmed: 315 calls happened against a 300-iteration cap.**
The most likely explanation, consistent with everything else measured tonight: the room's own lane (`plan`)
was flapping in and out of usability all evening (`guard.json`'s `usable_lanes` changed every 15-45 minutes
across the session), and `hold_stranded_lane()`/`resume_transient()` resume a held room by calling
`POST /run` on it whenever its lane comes back - exactly the path this room went through, repeatedly (the
audit log for this same room shows at least one prior recovery before its final failure at 19:40:27 UTC).
**If a `/run` resume resets the iteration counter rather than continuing to count against the conversation's
lifetime total, a room can be revived indefinitely by the very mechanism built to help stranded rooms, and
each individual run stays under the 300 cap while the room's cumulative work never converges.** This is a
hypothesis, not yet verified against the agent-server's own source or a reproduced test - confirming it
(does `/run` reset `current_iteration` to zero, or only unpause a run that was already mid-budget) is now
the first concrete step of whatever implements this plan, and changes Phase 1's shape:

* If resume resets the counter: **Phase 1 becomes "bound the room's lifetime iteration total across
  resumes," not "add a per-call ceiling that already exists."** That likely means `hold_stranded_lane()`
  itself should track and pass a shrinking remaining budget on each resume (as `max_iterations` in the
  resume call, if the canvas API accepts one on `/run` - check), or should stop resuming a room after some
  number of resumes regardless of the 20-attempt/6-hour bound it already has (a different axis: "resumed
  too many times" vs. "held too long").
* If resume does not reset the counter and 300 really is a lifetime cap: the 315-call figure needs a
  different explanation (the dashboard's "calls" metric and canvas's own iteration count may simply measure
  different things - worth confirming they are the same unit before concluding anything further from either
  number).

Phases 2-4 are unaffected by this correction - `branch_is_empty()` while alive, `condense` on the cache-read
signature, and writing the decomposition before dispatch are all still exactly right regardless of how the
iteration cap turns out to work.

## Resolved, 2026-09-16 - Step 0 answered, Phase 1 and 2 built and deployed, Phase 3 filed separately

**Step 0: resume resets the counter - confirmed by source, not guessed.** Read `openhands-agent-server`
1.47.0 directly off the `agent-canvas` container (`docker exec agent-canvas pip show
openhands-agent-server` -> `1.47.0`, source at `github.com/OpenHands/software-agent-sdk`;
`docker cp`'d `openhands/sdk/conversation/` and `openhands/agent_server/conversation_router.py` out for
inspection). `LocalConversation.run()`/`arun()` (`impl/local_conversation.py:1933,2135`) declare
`iteration = 0` as a **local variable at the top of each call**, checked against
`self.max_iteration_per_run` - which is set from the conversation's *persisted* `max_iterations`
(`ConversationState`, `state.py:108`), not from any running lifetime total. `POST
/api/conversations/{id}/run` (`conversation_router.py:284-312`, confirmed against the live
`/openapi.json` on 192.168.1.232 the same night) takes no body and no iteration argument at all - it
just calls `event_service.run()` -> `conversation.arun()`. There is no lifetime-iteration counter
anywhere in `ConversationState` or `event_service.py`. So **every `/run` call - including a resume -
resets the room's iteration budget to a fresh `max_iterations`**, confirmed live as `300` on all three
sampled rooms that night (`895df49c`, `53e0caf7`, `8cbb9aca`, via `curl
127.0.0.1:8000/api/conversations/search` on 192.168.1.232 - no session key even required for a read).
This directly matches the plan's own correction-section hypothesis: `hold_stranded_lane()` resumes a
held room via `POST /run` every time its lane comes back usable, bounded only by `HOLD_LIMIT=20`/
`HOLD_MAX_AGE=6h` (an axis for "is the lane ever coming back", not "has resuming it ever produced a
commit") - so a room can be resumed indefinitely by the mechanism built to help it, each individual run
staying under its own 300-call cap while the room's cumulative work never converges. The 315-vs-300
discrepancy is explained by this mechanism, not by a units mismatch between the dashboard's "calls" and
canvas's own iteration count (the plan's own alternative theory) - not separately verified, since the
resume-resets-the-counter finding already fully accounts for it and is the simpler explanation of the
two.

**Phase 1, built as the plan's correction section said it should be**, in
`devtools-stacks/host-scripts/room-outcome-audit`: a new `RESUME_ITERATION_LIMIT = 3`, a different axis
from `HOLD_LIMIT`/`HOLD_MAX_AGE` (:346-347, untouched), tracked in a new `known["resume_counts"][cid]`
that survives across a room's individual `held` entries (each of which is created and popped per
hold-resume-fail cycle). Before `hold_stranded_lane()` issues another `/run` to a room it has already
resumed `RESUME_ITERATION_LIMIT` times, it now calls a new `task_branch_empty(project, branch)` - reading
the branch straight off the room's own `tags.branch` (canvas already writes it there; confirmed live,
room `895df49c`: `tags.branch = "task/components-pie-js-pie-js-14-...-895df49c"` - no need to
re-derive `bridge.py`'s title-dependent `branch_name()` slug at all) - and refuses to resume a room whose
branch is still empty, marking it given-up (reusing the existing `held_gave_up` tombstone, so
`rig-panel-85`'s panel rendering already shows it distinctly with no further work). A room whose branch
already holds a commit is resumed exactly as many times as `HOLD_LIMIT` already allows - this axis is not
its problem. An unread branch (git error) does not count as evidence either way and the room is resumed
anyway - report-don't-guess cuts toward *not* stranding a room on missing data, the same posture already
used everywhere else in this file for a failed `fetch_room()`.

**Phase 2, the mechanism that actually recovers stalled work**, in `devtools-stacks/oh-telegram/bridge.py`:
`commit_progress_recover()`, called from the main poll loop next to `rereading()` whenever `status ==
"running"` and there are fresh events. Three rungs, mirroring `stuck_recover()`'s two-attempts-then-stop
shape, gated behind a cumulative ActionEvent count (`NO_COMMIT_RUNG1=50`, `NO_COMMIT_RUNG2=100`,
`NO_COMMIT_RUNG3=150` - roughly six times earlier than the measured 315-call failure, then double, then
triple, per the plan's own calibration note) so `branch_is_empty()` (a `git` shell-out per project) is
paid for only at a threshold crossing, never every cycle:
1. Rung 1 (50+ calls, branch still empty): a message into the conversation itself - commit what you
   have now, even partial - plus a quiet operator note.
2. Rung 2 (100+ calls, still empty): `POST /conversations/{id}/condense` (confirmed against the live
   `/openapi.json`, same call used to verify Step 0) *before* the second nudge.
3. Rung 3 (150+ calls, still empty): `agent_control(cid, "stop")` (the same stop call
   `stuck_recover()` already uses) and an operator notice carrying calls, elapsed minutes, prompt
   tokens, and "branch still empty".

A room whose branch already holds a commit is cleared out of this function's bookkeeping the moment that
is observed and is never nudged again for the rest of its life - the one invariant the plan named as
non-negotiable.

**Proof, and its honest limits.** `.scratch/test_phase1_resume_limit.py` and
`.scratch/test_phase2_commit_guard.py` import the actual shipped modules (not a re-implementation) and
monkeypatch only their networked calls (`fetch_room`, `error_classification`, `settled`, `urlopen`,
`branch_is_empty`, `send_message`, `say2`, `oh_post`, `agent_control`) against synthetic rooms and a
scratch git repo. Both pass, and together demonstrate every acceptance criterion this plan named: the
ladder fires at the right call counts, condenses before the second nudge, stops with all three numbers
at the third, a committing room is never nudged at any rung and across a room's repeated resumes, an
under-limit room resumes regardless of branch state, and an unreadable branch is treated as "unknown",
never as evidence. What this is *not*: a live, multi-hour replay of an actual oversized-file dispatch
running the ladder for real over wall-clock time - that would cost the hours the whole plan exists to
avoid spending blind, and none of this rig's four live rooms that night were a safe, disposable subject
for it (`895df49c` explicitly was not - a fresh, legitimately-working room on a task of the class this
plan is about).

**Deployed live to 192.168.1.232, both files, same night.** Patch script `rig/.commit-guard-and-resume-limit.py`
(`ast.parse` + marker + sha256 no-op guard, mode preserved, `.bak-commitguard` beside each file, following
`.deploy-refuses-a-no-op.py`'s pattern). Pre-patch md5 of both live files matched this repo's own HEAD
exactly (`bb68cee5...` bridge.py, `53a4ff29...` room-outcome-audit - no drift to account for, unlike
`rig-panel-85`'s review-server). Deployed: bridge.py 784718 -> 793121 bytes, room-outcome-audit 62025 ->
69344 bytes; both re-`ast.parse`d live after install. One real footgun found and fixed during this
deploy: `bridge.py.bak-commitguard` already existed on disk from an unrelated, much older change (dated
Aug 22) that happened to reuse the same generic suffix, and the patch script's `if not
os.path.exists(bak)` guard (copied from `.deploy-refuses-a-no-op.py`) silently kept that stale file
instead of writing a fresh backup - a real rollback attempt would have restored the wrong, much older
bridge.py. Caught by checking the backup's size/date against the deploy message before trusting it;
fixed by hand (stale file preserved as `bridge.py.bak-commitguard-STALE-preexisting-aug22`, the correct
pre-patch content - re-derived from this repo's own HEAD, md5-verified - installed as
`bridge.py.bak-commitguard`). Worth fixing in the pattern itself next time it is used: a per-patch unique
suffix, or a check that an existing backup's content actually matches the pre-patch file, not just that
a file exists at that path.

`oh-telegram` container restarted clean (no tracebacks, bot re-announced itself, uptime climbed
normally afterward). Live health after: `/api/dash/rooms` 200, `/api/conversations/search` 200, gateway
`/health/liveliness` "I'm alive!". All four live rooms re-queried read-only afterward and found exactly
where they were: `895df49c` still `running` and untouched, the other three unchanged in their own
terminal states. `room-audit.json`'s `held` was empty at deploy time (confirmed before patching), so
Phase 1's new code path has not yet had a real room to exercise live - it will the next time a room's
lane goes dark, same as `hold_stranded_lane()`'s existing code did before this change.

**Phase 3 (panel forwarding) is filed separately**, as
`docs/TASKS/proposed/rig-canvas-2026-09-16-forward-the-no-commit-ladder-to-the-panel.md`: cheap for the
resume-limit half (`resume_counts` already lives in `room-audit.json`, which `review-server` already
reads for `rig-panel-85`'s held/gave-up pills), open for the ladder half (`commit_progress_recover()`'s
state lives in `oh-telegram`'s own `STATE_PATH`, which `review-server` does not currently read at all -
finding whether that file is host-visible, and if not, deciding how it should reach the panel, is real
design work this session did not have room left to do carefully).

**Phase 4 stands as written** - a task-authoring convention, not a code gap. Nothing to build; the
recommendation is to keep writing a decomposition into a task file before dispatching against a large
single file, exactly as this plan already said.
