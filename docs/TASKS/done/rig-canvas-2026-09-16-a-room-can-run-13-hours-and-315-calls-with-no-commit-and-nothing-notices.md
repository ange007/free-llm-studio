---
id: rig-canvas-2026-09-16-a-room-can-run-13-hours-and-315-calls-with-no-commit-and-nothing-notices
project: free-llm
source: owner-request
severity: major
evidence:
  - "Measured live 2026-09-16 on room `a82e6190` (task `pie-js-16-one-class-with-270-members`): **315
    calls, 741 events, 49211 s (13.7 h) of wall-clock duration, 0 commits** on its task branch
    (`git log`/`git diff --stat` against the branch's own base showed zero divergence). Token accounting:
    **19,800,865 prompt tokens against 96,378 completion tokens**, of which **17,780,342 were cache
    reads** - the signature of a context-exhaustion loop, re-reading the same large file repeatedly
    without landing durable progress. `spend: $0.003184125` against a `budget: $2.0` - nowhere near a
    dollar limit, because the underlying route (opencode-go) prices near zero; a dollar budget cannot
    function as a circuit breaker for a cheap-token provider."
  - "The room was stopped by hand (`POST /api/dash/room {action: stop}`) and the same task handed to a
    fresh, isolated agent with no prior context - the task file itself pre-designed the six-module split,
    so the fresh attempt only had to execute a known plan rather than re-derive one inside its own budget.
    That difference (a plan supplied vs. a plan discovered under context pressure) is itself evidence
    about where the failure came from."
  - "**Ordinary task dispatch has no iteration cap at all.** `start_conversation()` in
    `devtools-stacks/oh-telegram/bridge.py` takes a `max_iterations` parameter (`:2406`), and it *is*
    honoured for three specific call classes with real, working precedent -
    `REVIEW_ITERATIONS = 80` (`:10177`), `CONFLICT_ITERATIONS = 100` (`:11148`),
    `GOAL_ITERATIONS = 200` (`:7604`) - but the ordinary handoff-to-next-task path
    (`:5451`, the one that dispatched this room) calls `start_conversation()` with no `max_iterations`
    argument at all, so it defaults to `None`: unbounded. A room doing ordinary coding work has a looser
    leash than a review or a conflict resolution."
  - "**`stuck_detection: True` is already on for every room** (`bridge.py:2469`) and is a real, working
    canvas-native mechanism - but by its own design it catches literal repetition (repeated
    action-observation, action-error, monologue, alternation, context errors), not a model that keeps
    making *differently-shaped* tool calls (reading different ranges, re-deriving analysis from a
    different angle) while never converging on a commit. 315 varied-looking calls with a huge cache-read
    footprint is exactly the shape that would not necessarily trip a repetition detector."
  - "**A live 'no commit yet' check already exists as code, and is never used while a room is running.**
    `branch_is_empty(cid, projects, branch)` (`bridge.py:9541`) does precisely the right thing - reads
    whether a task's branch holds any commit at all - but its only two callers
    (`bridge.py:9570`, `:11718`) are both **end-of-room** paths: cleaning up an empty branch after a
    handoff, and deciding whether to ask about merging. Nothing calls it *during* a room's life to notice
    that 300 calls have passed and the branch is still empty."
  - "The task file this room was working (`docs/TASKS/pie-js-16-one-class-with-270-members.md`) already
    named the exact reason large, single-file refactors are dangerous for an agent: 270 members at one
    indent, 4985 lines, a stylesheet occupying nearly 500 of them - a file too large to hold in view at
    once, which is exactly the shape context-exhaustion loops happen against. The task file's own
    ordering note - 'not while another agent is inside the file... in one pass with nothing else in it' -
    shows the task's author already knew this file demanded unusual care, and nothing downstream of that
    written caution actually enforced anything."
acceptance: "A room doing ordinary coding work - not just review/conflict/goal work - has a real,
  enforced ceiling on runaway, unproductive iteration, and something notices *during* the run rather than
  only at cleanup. At minimum: (1) ordinary task dispatch passes a real `max_iterations` (a
  `TASK_ITERATIONS` constant, following the existing `REVIEW_ITERATIONS`/`CONFLICT_ITERATIONS`/
  `GOAL_ITERATIONS` precedent - argued, not copied blindly, since ordinary tasks vary far more in size
  than a review pass); (2) `branch_is_empty()` is called periodically against a running room once it
  passes a call/event threshold, and a room that is still empty after that many calls is nudged
  explicitly or flagged the same way `hold_stranded_lane()` already flags a dead-lane room - proven by
  reproducing a bounded version of this exact scenario (a task against an artificially oversized single
  file) and showing the new mechanism catches it well before 300 calls, not after. Explicitly out of
  scope for this task: actually building the fix - this is the analysis and the design options, filed
  per the owner's own instruction to analyse before building."
generated_by: owner-request
proposed_on: 2026-09-16
status: done
outcome: "this file's own acceptance scoped it to analysis and design options, explicitly excluding
  building the fix ('Explicitly out of scope for this task: actually building the fix'). The analysis
  was delivered in full (four ranked options, ruling out a dollar-budget ceiling with measured evidence)
  and was acted on the same night: the sibling file
  rig-canvas-2026-09-16-forward-the-no-commit-ladder-to-the-panel records that 'Phases 1 and 2 of the
  parent plan are built, tested... and deployed live to 192.168.1.232 the night this was filed' -
  room-outcome-audit's resume-iteration limit and commit_progress_recover()'s no-commit ladder, i.e.
  Option A/B from this file's own ranking. Re-read 2026-09-27: no further action is owed by this file
  itself; Phase 3 (forwarding the ladder's state to the panel) is tracked separately and left open."
---

# A room can burn 13.7 hours and 315 calls with zero commits, and nothing was watching

This is the direct, evidence-based answer to the owner's question: how do we stop this happening again,
and still get this kind of work done. Four independent gaps, found by reading the actual dispatch code,
not guessed - and four options that follow directly from what already exists in this codebase, ranked by
how much they cost to build against how much of this specific failure they would have caught.

## Option A - give ordinary tasks a real iteration ceiling (cheapest, most direct)

`start_conversation()` already supports `max_iterations`, and three other call classes already use it
successfully (review: 80, conflict resolution: 100, goal-tracking: 200). The path that dispatched this
room - and every ordinary coding task - passes none at all. A `TASK_ITERATIONS` constant, sized by
argument rather than copied from the others (an ordinary task's right size depends heavily on what it is,
unlike a review pass which is comparatively uniform), would have stopped this room at whatever ceiling was
chosen, converting an open-ended 315-call run into a bounded, known failure the operator sees promptly
instead of thirteen hours later.

**Tradeoff to weigh**: too low a ceiling starves a genuinely large task of the calls it needs. This is
exactly why a single copied number is the wrong move and the constant needs its own argument, possibly
scaled by something already known at dispatch time (an estimate of file size, or a manually-set flag on
tasks the operator already suspects are large, like this one clearly was).

## Option B - watch for "still no commit" while the room is alive, not just at cleanup

`branch_is_empty()` already exists, already does the right check, and is never called while a room is
running - only when a room hands off or asks to merge. The same poll loop that already tracks conversation
state could call it once a room passes a threshold of calls or wall-clock time, and either:
- nudge the room directly ("you have made N tool calls and produced zero commits - stop analysing, commit
  something now, even partial"), the same shape as the room's own text-nudge mechanisms already in
  `bridge.py`, or
- flag it into the same hold/notice path `hold_stranded_lane()` already uses for a room whose lane died,
  since both are "something is wrong with this room and a human or a policy should look," just with a
  different cause.

This is the most targeted fix for the *specific* shape measured here - not a generic timeout, but the
actual missing signal ("zero commits this deep into a run is itself the anomaly").

## Option C - use canvas's own `condense` against the cache-read signature

17.8 of the 19.8 million prompt tokens were cache reads - the model re-reading the same enormous context
window on almost every call rather than making room for new reasoning. Canvas exposes a native
`POST /conversations/{id}/condense` endpoint (part of the native-capabilities audit already done this
session, not yet adopted anywhere in this rig - see the standing plan for replacing home-grown mechanisms
with canvas's own). Triggering it once prompt-token growth or cache-read ratio crosses a threshold
addresses the *mechanism* of the failure (context bloat) rather than only its symptom (no commits) - the
two options are complementary, not alternatives.

## Option D - task authoring: hand the model a plan, don't make it discover one under pressure

The difference this session actually measured, not just theorised: the failed 13.7-hour room had to
*derive* the six-module split from a 4985-line file inside its own context budget. The fresh retry
succeeded (or at least started cleanly) because the task file already carried the finished split table -
which module gets what, and the evidence that each grouping is already a real unit in the code. For a task
whose size is known in advance (measured, dated evidence already existed in this exact task file), doing
the decomposition work once, in writing, before dispatch, is cheaper than paying an agent to rediscover it
under its own clock - and it is not a code change at all, just a discipline for how a task like this gets
written before it is ever sent to a room.

## What does *not* work here, measured directly

A dollar-budget ceiling (`budget: $2.0`) is not a working circuit breaker for this failure - the room spent
$0.003 of it. Any near-free or subsidised route (this rig has several) needs a token-count or iteration
ceiling, not a cost one, because cost stops meaning anything once the price per token approaches zero.
