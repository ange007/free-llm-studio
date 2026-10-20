---
id: rig-panel-2026-09-22-a-rooms-own-fatal-mark-cannot-know-the-gateway-recovered
project: free-llm
source: analysis
severity: major
evidence:
  - "The rig-wide lane outage today (fixed by `5a41b81` (archive: «fix: the missing-lane bypass never fired, and it cost a rig-wide…»), root cause a missing auth header in
    `lanes_missing_from_router()`) left 13 rooms in `execution_status: error`, every one of them with
    a `ConversationErrorEvent` reading `litellm.BadRequestError ... Invalid model name passed in
    model=review` or `model=code`. `room-outcome-audit`'s `resume_transient()` read each one's own
    `error_classification(cid)`, got `retryable: false` from canvas, set `known[\"classified_fatal\"]
    [cid] = True`, told once, and `continue`d - permanently. None of the 13 was ever retried
    automatically; state read after: `tries=0 fatal=True` on 8, `tries=2..3 fatal=True` on 5. I
    resumed all 13 by hand through `/api/dash/room` after independently verifying the gateway fix (100
    aliases readable, a live one-token probe of `code` answered); all 14 rooms (13 plus the one already
    running) came back `running` and none re-failed within the next minute."
  - "`resume_transient`'s own docstring is explicit about why `retryable: false` is trusted absolutely:
    two rooms sat in bare `error` for three days on 2026-09-13 because nothing read canvas's own
    classification at all. That fix (trust canvas, never retry a `false`) is correct for a room whose
    *own* problem is permanent - a typo'd model name, a project with no `.git`. It is wrong for a
    *rig-wide* outage, where canvas is classifying an error about a model that was, at the moment of
    the call, genuinely absent from the router - and stays classified that way forever after, even
    once the router is fixed, because the classification is computed once from a stored event and
    never revisited."
acceptance: "a room whose stored error text matches a known lane-outage pattern (the same
  `LANE_MISSING_MARKS` family `bridge.py` already matches on: 'invalid model name', 'no healthy
  deployments', 'no deployments available for selected model') is retried at least once after
  `lanes_missing_from_router()` (or an equivalent live check) reports the lane now served, even though
  canvas classified it `retryable: false` - and a room whose error does not match one of those patterns
  keeps today's behaviour exactly, reported once and never auto-resumed."
generated_by: operator
proposed_on: 2026-09-22
---

# A room's own fatal mark cannot know the gateway recovered

`resume_transient()` in `room-outcome-audit` is right to trust canvas's `retryable: false` for a room's
own, private failure. It has no way to be right about a *rig-wide* one: the classification is computed
once, from the error text already on the room, and canvas has no way to know that the model it says is
"invalid" is back a minute later. Today that produced 13 rooms silently stuck for between 52 minutes and
6.4 hours, each already told about once and then never touched again - exactly the "впала" +
"повторювати марно" state the panel shows, and exactly what looks like "треба людина" even though the
actual fix needed zero human judgment, only a live check the code already has elsewhere.

## What already exists to lean on

- `bridge.py` already carries `LANE_MISSING_MARKS` - substring matches for "invalid model name", "no
  healthy deployments for this model", etc. - used to tell a lane-outage error apart from other kinds
  of failure.
- `litellm-reload`'s `lanes_missing_from_router()` (just fixed, `5a41b81` (archive: «fix: the missing-lane bypass never fired, and it cost a rig-wide…»)) already asks the router,
  authenticated, which aliases it currently serves. `room-outcome-audit` runs on the same host network
  as the gateway is reachable from and could ask the identical question, or `bridge.py`'s classifier
  could be reused/imported rather than re-implemented.

## What is missing

`resume_transient()` has no path from "canvas said false" back to "but the thing canvas was reacting to
has since changed". The cheapest fix is not to stop trusting `retryable: false` in general - that
would resurrect the three-day-stuck-room bug - but to give lane-outage-pattern errors one extra, narrow
escape hatch: check whether the lane the room was on is served *now*, and if so, retry once, same as
any other transient. A room that is fatal for a real reason (bad project, malformed request unrelated to
lane availability) never matches the pattern and is untouched by this.

## Not done here

I resumed the 13 stuck rooms by hand this time (verified live, none re-failed). This task is the
mechanism so the next lane outage does not again require someone reading `room-audit.json` state by
hand to notice 13 silently abandoned rooms.
