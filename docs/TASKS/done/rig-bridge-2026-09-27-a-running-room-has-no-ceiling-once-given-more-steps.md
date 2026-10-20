---
id: rig-bridge-2026-09-27-a-running-room-has-no-ceiling-once-given-more-steps
project: free-llm
source: measurement
severity: critical
depends_on: []
evidence:
  - "Measured 2026-09-27: room `af4b7d15` (pie-js-12, dispatched 2026-09-24T04:00:58Z) is still
    `execution_status: running` in its own live `base_state.json`
    (`/root/.openhands-canvas/agent-canvas/conversations/af4b7d15ffc84837bcaf8222a2c0f99e/base_state.json`)
    **65.6 hours** after dispatch (`duration_s: 235711` from the panel API), having made 385 main-agent
    calls and produced 1 409 events over 15 pages of `/conversations/<cid>/events/search`, and consumed
    **21 104 765 prompt tokens** total. Its `max_iterations` field reads `300`; its own event stream
    carries exactly one `MaxIterationsReached` `ConversationErrorEvent`, meaning it was already given
    more steps once and kept going past its original ceiling."
  - "`bridge.py`'s `HANDOVER_EVENTS` is `1200` (env-overridable, unset here). `af4b7d15` is already past
    it at 1 409 events. But `maybe_auto_handover()` (bridge.py, ~line 9930) returns `None` immediately
    unless `status in (\"finished\", \"error\")` - read directly from the function body: `if status not
    in (\"finished\", \"error\"): return None`. A room that is neither finished, errored, nor silent
    (i.e. it keeps making calls, so the separate stall/silence detector never fires either) has no path
    to hand-over, however many events or hours it accumulates."
  - "`review-server`'s panel already has a human-facing mechanism for the wall itself - a card is raised
    for every `MaxIterationsReached` room with requeue/abandon buttons (`grep -n
    'a-room-that-runs-out-of-steps-can-be-given-more' /usr/local/bin/review-server`, ~12 hits) - so the
    *first* wall is handled. What is measured missing is the *second* one: nothing re-applies any check
    after a room is given more steps and keeps running past them a second, third, or Nth time."
  - "The room's own project (`components/pie-js`) has at least three other pie-js rooms competing for
    the same worktree/branch namespace and review capacity in the same 14 days
    (`0c6429f5`, `ea78bf37`, `0b043ca4`); a room occupying a branch for multiple days without reaching a
    review is a real opportunity cost measured in wall-clock, not only in tokens (this lane's spend was
    $0 - `openrouter/openrouter/free` - so the cost here is exclusively time and rate-limit budget, not
    money)."
acceptance: "a room whose `execution_status` is `running` and has exceeded some stated bound - either a
  wall-clock duration (for example 2x the lane's expected task duration) or a step count re-crossing
  `max_iterations` again after already having been given more once - is force-evaluated by the same
  hand-over/stop machinery that already runs for `finished`/`error`, regardless of `execution_status`.
  Verified by: `af4b7d15` itself (or its successor, if it has been handed over by the time this runs)
  showing a hand-over event, a stop, or an escalation card within one `goal-watch.py` pass after the new
  check is deployed - read from `state.json`'s `rooms` record or the room's own `base_state.json`
  `execution_status`, not inferred."
generated_by: measurement
proposed_on: 2026-09-27
---

# A running room has no ceiling once it is given more steps

## What it is

`maybe_auto_handover()`, the only mechanism that ever moves a room past a spent history onto a
successor, refuses to act unless the room's `execution_status` is `finished` or `error`. A room that
keeps making calls - never silent, never erroring out terminally - stays `running` forever as far as
this check is concerned, however many events, hours, or tokens it accumulates. `af4b7d15` demonstrates
the shape concretely: it already hit `MaxIterationsReached` once, was evidently given more steps (it
is now at 385 calls against a configured ceiling of 300), and is still going 65.6 hours later, past its
own `HANDOVER_EVENTS` threshold of 1 200 (at 1 409) with **no second check of any kind**. The panel's
existing "give it more steps" button handles the *first* wall correctly (a human sees a card and
decides); nothing handles what happens after that decision is made and the room just keeps running.

## What it should become

`running` stops being a status that exempts a room from every safety check. Once a room's own
accumulated events, wall-clock age, or call count crosses a second, explicit bound after it has already
been given more steps once, the same hand-over/stop path that `finished`/`error` rooms already go
through runs against it too - forcing either a hand-over to a successor (preserving the branch, as the
existing mechanism already does for `finished`/`error`) or a stop with a card, rather than silent
indefinite continuation.

## How to check it is done

Deploy the new check, then watch `af4b7d15` (or whatever room is in this shape at the time) for one
`goal-watch.py` pass: its `state.json` `rooms` record should show a hand-over (`handed_over` key set) or
a stop event, and its live `base_state.json`'s `execution_status` should change away from `running`
within that pass - not inferred from a log line, read from the actual state file.

## Boundaries

This does not change the first wall (the panel's existing `MaxIterationsReached` card and its
requeue/abandon buttons) - that mechanism works as designed and is left alone. This is specifically
about the gap the first mechanism leaves open: nothing re-checks a room after it has been let past that
wall once.


## Note, 2026-09-27 (operator)
The named example af4b7d15 (pie-js-12) was requeued from the panel on 2026-09-27: its tree had lost its git link and every vitest run died of SIGBUS on the soft NFS mount, so more steps could not help. The gap this task names - no second ceiling after `continue` - still stands.

## Note, 2026-09-27 (agent pass) - not yet moved to done

Implemented in `bridge.py` (not yet deployed - see below): `second_ceiling_reached(cid, row)` checks
two independent bounds - `SECOND_CEILING_CALLS = 600` (2x the measured `max_iterations` of 300) via
`conversation_calls`, or `SECOND_CEILING_HOURS = 24` since the branch's own last commit (`git log -1
--format=%ct`, run through `oh_post`) - and `maybe_auto_handover`'s status gate now accepts `status ==
"running"` when one of those fires, instead of returning `None` outright for anything but
`finished`/`error`. The rest of the function (stop, commit, hand over to a successor, rebind the
topic) is untouched - this only widens what is allowed to reach it, per the acceptance's own wording
("force-evaluated by the same hand-over/stop machinery"). A `room_notice` is raised naming the bound
crossed, which is the "card or notice" the acceptance asks for (through the panel's existing notices
feed, not a new one).

Where the numbers came from, plainly: `SECOND_CEILING_CALLS` is derived (2x the one constant this rig
has measured consistently, `max_iterations=300`, across every room checked in
`docs/research/2026-09-27-why-rooms-do-not-finish.md`). `SECOND_CEILING_HOURS` is a weaker estimate -
no clean "typical full task" duration exists in this rig's own measurements from this pass. The one
completion-rate data point available is `dd27b3bd`'s fix round (68 real minutes for a 30-iteration
re-run, ~2.3 min/iteration; projected to a full 300-iteration budget, ~11.3 h of continuous work), and
24 h doubles that projected active-work rate as a margin for the idle time real rooms spend waiting on
tools and gateway backoff. This is stated as an estimate, not a measurement, because it is one: nobody
should read `SECOND_CEILING_HOURS=24` as derived with the same confidence as the call-count bound.

**Proof done:** a local replay (`bridge.py` imported directly, network calls stubbed - see the
refusal-streak task's note for the mechanism) constructed an af4b7d15-shaped case - `recall_goal`
returning a real-looking row, `conversation_calls` returning 650, `status="running"` throughout, never
`finished`/`error` - and confirmed `maybe_auto_handover` now reaches `start_conversation` and returns a
heir id, where before this patch it returned `None` unconditionally for any non-terminal status. A
second case at 50 calls and a 1-hour-old commit confirmed an ordinary running room under both bounds is
still exempted exactly as before (the "first wall is unchanged" boundary this task states).

**Proof NOT done:** no real room and no replay inside the container - no working ssh key for devtools
LXC 109 was available this session, `wsl` invocations were refused by the sandbox, and the Proxmox MCP
answered 401 (unconfigured for this session). The acceptance's own live check - af4b7d15 or a
successor showing a hand-over event within one `goal-watch.py` pass after deployment - was not
performed, and af4b7d15 itself has since been requeued (see the operator note above) so it is no longer
available as the live test case; whatever room is next in this shape at deploy time should be used
instead. Left in `proposed/`, not `done/`.

## Closed 2026-10-11

Fixed by 0f142374 (archive) ('a running room past a second ceiling is now handed over like a finished one'); tests/test_ceiling_handover_keeps_one_branch.py.
