---
id: room-delegation-00-a-lane-has-a-seat-count
project: free-llm-studio
source: owner-request
severity: major
depends_on: []
evidence:
  - "The only concurrency limit that exists today is global and lane-blind: `OH_MAX_CONCURRENT_RUNS=2`
    (canvas config, per the native-migration plan). It caps how many conversations may take a step at once
    across the whole rig - it knows nothing about *which model* those conversations are spending."
  - "Per-room keys (`rig-model-13`, landed 2026-09-13) cap a single room at `rpm: 60`. That is a rate cap on
    one room. Nothing caps *how many rooms* may sit on the same deployment at the same time, which is the
    quantity that actually collides with a provider's limit."
  - "The pool is narrow enough that collision is the normal case, not the edge case. `model-plan --check`
    today: `reasoning: every candidate is on a provider that already leads a lane (nim, opencode-go,
    openrouter-free) - left alone`. Three providers carry every lane."
  - "The planner already measures the real caps it would need to divide by - from tonight's own
    `model-plan --check` output: `to the fallbacks gemini-3.5-flash-lite 250000 tokens/min - 3 of our steps
    need 300000`, `volume reserve: nvidia/nemotron-3-super-120b-a12b 57600 requests/day`, `reserved at
    opencode-go: 10 requests/day (54 in total)`. The numbers exist; nothing spends against them as a budget."
  - "Concurrent load degrading a lane was measured live tonight, not hypothesised: the independent overseer
    pass found `llm-verify -> plan FAIL 150.1s timed out`, `model-watch --always -> plan SLOW TimeoutError`,
    and two raw `POST /v1/chat/completions` returning `HTTP 000` after 90s each, while several rooms were
    live. `guard.json`, written after the failing config went in, still listed `plan` among `usable_lanes`."
  - "A fresh install piles everything onto one provider by default: `rig-repo-05`'s 2026-09-13 pass found
    `model-bootstrap` put **all 18 deployments** on OpenRouter and both agent lanes on a paid model, which
    answered `402`. The rig recovered unaided via `model-guard` + `canvas-lane-follow` - but that recovery is
    not owed by anything, and it is the only thing that spread the load."
acceptance: "a lane has a stated maximum number of simultaneously-live conversations, derived from that
  deployment's own measured limit rather than guessed; a dispatch that would exceed it is refused with the
  reason and the lane named, not silently queued; and the count a decision is made against is read from the
  canvas's own live conversation list at decision time, never from a counter the rig maintains."
generated_by: owner-request
proposed_on: 2026-09-13
owner_decision: "2026-09-28: deferred until output trimming (rig-canvas-2026-09-24-the-implementer-fills-its-context-in-five-calls) is measured in ordinary rooms; the same cause killed the sub-agent pilot"
priority: P2
estimate_h: 8
triage: "no per-lane seat count in rig-autodispatch; owner deferred 2026-09-28 until trimming measured (2026-10-13)"
---

# A lane can seat N conversations, and nothing counts the chairs

The owner's observation, raised while considering whether rooms should delegate work to subagents: if the
same model backs many tasks and many agents at once, the provider's own limits are what break first, so a
model needs a cap on *how many tasks it may serve simultaneously* - not only a rate cap per caller.

That is a gap today, before any delegation work. Two rooms on `code` and a reviewer on `review` may all
resolve to the same deployment, because three providers carry every lane (evidence above). Each room is
individually within its `rpm: 60` key cap and the fleet is within `OH_MAX_CONCURRENT_RUNS=2`, and the
deployment underneath can still be over its own limit - nothing in that chain is looking at the quantity that
matters.

## The unit to limit, and why it is not RPM

A conversation is not a request. It is a bursty series of requests spread over minutes, with long gaps while
tools run. Capping RPM directly is already done in the right place - the per-room key, and LiteLLM's own
deployment limits. What is missing is one level up: **how many conversations may be alive on a deployment at
once**, chosen so their aggregate steady-state rate stays under that deployment's real cap.

That number is derivable from things the rig already measures rather than invented:

```
seats(lane) ≈ rpm_cap(deployment) / observed_rpm_per_room(lane)   ... with a margin
```

`rpm_cap` the planner already prints per deployment. `observed_rpm_per_room` is newly measurable **because**
`rig-model-13` landed per-room keys tonight - `LiteLLM_SpendLogs` now attributes requests to a room, so the
real rate one room sustains on a lane can be measured rather than assumed. This is the first thing that
per-room attribution makes possible that was impossible yesterday, and it is worth saying so plainly.

## Derive the count; do not keep one

Every maintained piece of state on this rig that could drift from reality, did, and tonight found four in
one night: `guard.json` still calling `plan` usable after it had gone dead; the nightly bench's staleness
clock reading a stamp the bench never writes; the repo mirror 267 lines behind the live tools; the bridge's
own `_DISK_SEEN` snapshot deleting externally-written state because reading the file refreshed it.

So the seat count must be **derived at decision time** from the canvas's own live conversation list - which
already returns `current_model_id` per conversation (`ConversationInfo`, confirmed present in the 110-path
API this rig runs) - not from a counter the rig increments on dispatch and decrements on finish. A counter
has to be right across crashes, restarts, rooms deleted from the panel, rooms killed by
`room-outcome-audit`, and the hypervisor going down mid-run, which happened tonight. A derived count is
right by construction.

## Refuse, do not queue

When a lane is full the dispatch should be **refused, with the lane named and the current occupancy stated**,
and the caller left to decide - retry later, run the work inline, or ask for a different lane.

Queueing is the tempting alternative and it is the dangerous one, because of a starvation shape this design
would otherwise walk straight into: a parent room holding a seat on `code` spawns a subagent that also needs
`code`; the lane is full; the subagent waits for a seat that only frees when the parent finishes; the parent
is waiting on the subagent. Refusing cannot deadlock. This is also why `-01`'s delegation tool must treat a
refusal as an ordinary, expected answer rather than an error.

## What must not change

The gate is **fail-open**: if the lane cannot be determined, or no cap is recorded for it, dispatch proceeds
exactly as it does today. Nothing about the single-room path that has worked all night changes, and no
existing dispatch starts failing because a new subsystem has an opinion.

## Open questions for the owner

1. **Where the cap is written.** `providers.yaml` already carries per-deployment facts and is already
   rewritten by `model-plan`/`model-autoroute`; a `seats:` field there would be near the numbers it is
   derived from, but it would also be inside a file two automations rewrite - the same trap
   `rig-model-36` was filed for. `/etc/rig.conf` is stable but far from the measurements. Worth deciding
   before building.
2. **Whether reviewers count against the same seats as workers.** A reviewer is a real conversation spending
   real tokens on the lane, so arithmetically yes - but making a review wait behind two workers is how a
   finished task sits unreviewed. A small reserved allocation for reviewers may be worth the complexity;
   it may not.
3. **What a refusal should do to the dispatch that hit it** - vanish with a message, or land as a task card
   in a `waiting for capacity` state the panel shows. The second is more work and much more visible.

## What the real subagent mechanism changes here (added 2026-09-21)

`room-delegation-01` was rewritten after its premise was measured and found wrong: a subagent is a
`TaskAction` **inside** an existing conversation, not a new conversation. It takes no seat, no key and no
entry in the room list. Two consequences for this task, pulling in opposite directions:

**The starvation argument dissolves.** The deadlock this task warned about - a parent holding a seat on
`code` spawns a child that also needs `code`, the lane is full, the child waits for a seat the parent is
blocking - cannot happen. A subagent never asks for a seat. The "refuse, do not queue" rule is still right,
but it no longer has this shape behind it, and the paragraph naming it should be read as history.

**The seat-counting argument survives untouched, and gets slightly worse.** This task was always justified
independently: rooms already collide on three providers, with no subagents anywhere. That is unchanged. What
is new is that a subagent spends against the *same deployment* as its parent while being invisible to any
count derived from the conversation list - a room running `code-explorer` on `bulk` is one conversation
making two agents' worth of requests. So a count derived from live conversations now understates real load,
and the margin in `seats(lane)` has to absorb it.

So this task is **not** made unnecessary by `room-delegation-01`. One of its arguments is retired; its own
reason for existing is not, and the new mechanism adds a measurement problem it did not have before.

> A draft, not a task. Written 2026-09-13 at the owner's direct request, as the safety half of the
> delegation idea in `room-delegation-01`. This half is worth deciding on its own merits: it is useful
> today, with no subagents anywhere, because rooms already collide on three providers.
