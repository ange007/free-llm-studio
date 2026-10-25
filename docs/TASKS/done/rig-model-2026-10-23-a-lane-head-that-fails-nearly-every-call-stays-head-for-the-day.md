---
id: rig-model-2026-10-23-a-lane-head-that-fails-nearly-every-call-stays-head-for-the-day
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "Gateway usage of 2026-10-23 (day rows, LXC 104 at 11:52 UTC): alias condense served by nvidia_nim/stepfun-ai/step-5-preview - 37 calls, 36 failed, every failure `litellm.Timeout ... timeout value=120.0`; its fallback condense-fb3 (openrouter/cohere/north-mini-code:free) served 116 calls with 0 failures"
  - "Same day: alias strong served by nvidia_nim/z-ai/glm-5.3 - 28 calls, 27 failed, while it was the head"
  - "litellm journal, last 24 h: 864 lines `chain_deadline: 240 s of this request's 240 s spent ... not opening condense-fbN` - a condensation that spends 120 s on the dead head has too little of its 240 s left for a slow fallback and fails whole"
  - "core/litellm/modelplan/ordering.py `head_blocked` (lines 95-109): the answer-evidence and latency legs are `loop and ...`, i.e. room lanes only; `condense` is not a loop lane (`scoring.is_loop`), and no leg reads a head's share of failed calls on THIS lane"
  - "core/litellm/model-health keys its record by route (`basket|model`) over every lane the route serves, and `stability.head_failed` reads `reliability_record` (per provider/deployment, day buckets with a half-life): the top model heads six lanes (code, strong, reasoning, plan, bulk, condense), answers on most of them, and so never reaches the rest threshold (Wilson lower bound 0.35 of its blamed calls) for the one lane it times out on"
  - "core/litellm/latency_plan.py `--adapt` (every 5 min, quota-replan) is the one pass that already reads the spend log per deployment for the last 30 min: it keeps the lane of every SUCCESS (`build_stats`, `lanes`) but drops the lane of a failure, counts Timeout-class rows only, and its only verdict is a `slow` flag that moves a route later 'among equally fit routes' - never a removal; a head rated above its band stays head"
  - "Related, not the same: docs/TASKS/proposed/rig-model-2026-10-21-a-lane-that-times-out-moves-to-its-next-link.md moves one ROOM off a head after two timeouts; the condense lane is used by every room's condenser and the head stays for all of them"
acceptance: "tests/test_latency_plan.py: a deployment with 36 Timeout rows and 1 success in the last hour on lane X is marked `failing` for lane X by `adapt_cfg` (and not for a lane where it answers), with 2 failures in 37 it is not, and the mark clears after the share falls back; tests/test_lane_head_defects.py::test_a_head_that_failed_most_of_its_recent_calls_on_the_lane_does_not_lead fails before the change and passes after it (the failing head is not chosen as head while another link of the lane answers; it still heads a lane where it is the only live link; `head_failed` names the reason so `hold_head` replaces an incumbent); the rest of both files and tests/test_adapt_contract.py stay green."
check: "python3 -m pytest -q tests/test_latency_plan.py tests/test_lane_head_defects.py tests/test_adapt_contract.py"
generated_by: agent
proposed_on: 2026-10-23
estimate_h: 6
files: core/litellm/latency_plan.py, core/litellm/modelplan/write.py, core/litellm/modelplan/preview.py, core/litellm/modelplan/state.py, core/litellm/modelplan/ordering.py, core/litellm/modelplan/stability.py, core/litellm/modelplan/settings.py, tests/test_latency_plan.py, tests/test_lane_head_defects.py
---

# A lane head that fails nearly every call on its lane does not stay head

The change is in the CORE (`free-llm-core`): the heads of the lanes are the planner's (`core/litellm/modelplan`), fed by `latency_plan --adapt`;
nothing in this repo picks a lane head (the rig reads the lanes the gateway publishes; the room ladder moves a ROOM, which is the related task). Per
docs/OPERATOR.md "Changing a gateway file" the edit is made in a worktree of `~/Domains/free-llm-core` and the rig re-pins (`rig/core-pin`); the tests
named below are the rig's tests of the pinned core, they run in a CT 109 slot after the re-pin. The rig side of this task is empty: no rig file changes.

## What was measured

`step-5-preview` was the head of `condense` and kept it while 36 of its 37 calls timed out (evidence 1); every condensation waited 120 s on it before a fallback
that answers every time, and many ran out of their chain's 240 s (evidence 3). `strong` had the same with glm-5.3 (evidence 2). Three existing rules each
look at part of it and none sees it (evidence 4-6): the answer-evidence and latency legs of `head_blocked` are room-lane rules; `model-health` and
`reliability` are per route over all lanes, so a route that answers elsewhere never rests for one lane; `--adapt` reads the spend log per deployment but
only sets a `slow` tie-break, and loses the lane of a failure.

## The one owner and the change

One owner for "which model heads a lane": `modelplan.ordering.head_order` (`head_blocked`) for who may start leading, and `stability.head_failed` for
who may stay. The new fact they both read comes from the one pass that already reads the spend log by deployment and lane every 5 minutes, `latency_plan`:

1. `latency_plan.build_stats`: keep the lane (the 4th column `RECENT_SQL` already returns for every row, failures included) of a failed row, in
   `lanes[lane]["fail"]` (epoch list), counting the same failure classes `model-health` blames (a Timeout, a connection error, a 5xx; never a 429, a
   context overflow, a missing key or a row the chain cut at its own budget - `rig_capped`).
2. `latency_plan.adapt_cfg`: per row (lane, deployment), over the last `HEAD_FAIL_WINDOW` (60 min): when it has at least `HEAD_FAIL_MIN_CALLS` (5) calls
   on the lane and a failed share above `HEAD_FAIL_SHARE` (0.5), write `model_info.adapt.failing = {share, calls, at}` on that lane's row; clear it when the share is
   back at or under half the threshold (hysteresis, as `slow_verdict`), with the same `DWELL` and `REORDER_GAP` so a flip is at most one reorder per 30 min.
   The thresholds are read from the policy (`head_failing: {share, min_calls, window_min}`), the constants above are the defaults; no provider or model name.
   A flip returns `ADAPT_REPLAN` with only that row's lane in `ADAPT_LANES_LINE` (`write.lanes_holding` takes the lane, not every lane the model sits in).
3. `latency_plan.failing(cfg)` (as `flags(cfg)`): `{(lane, litellm model): True}`; `preview.py:65` loads it into `state.ADAPT_FAILING` beside `ADAPT_SLOW`.
4. `ordering.head_order`: after the `head_blocked` filter, drop the rows `state.ADAPT_FAILING` marks for this lane, unless that leaves none (a lane's last
   live link is untouched, as in the slow rule). `stability.head_failed`: return `"it failed %d of %d calls on this lane in the last hour"` for an incumbent so marked, so
   `hold_head` does not keep it. The failing row stays in the chain as a link (nothing is removed; the router's own cooldown still applies).
5. The rule is universal and per lane: a route that answers on `code` is not touched there.

## How to verify

In the core worktree, `pytest` of the modelplan and latency tests; then `rig/core-pin <core-branch> --allow-unmerged` on a rig branch and
`rig/slot-test <slot> tests/test_latency_plan.py tests/test_lane_head_defects.py tests/test_adapt_contract.py` once; live (read-only, after the ship):
`model-plan --adapt` prints `adapt: re-plan lanes condense` when a head fails above the threshold, and `/etc/litellm/config.yaml` has `adapt.failing` on that row.

## Out of scope

The per-room cool-down (its own task, evidence 7), the chain deadline (240 s of the request), the condenser's prompt, the shared rate cap of one provider key
(`rig-model-2026-10-20-one-key-rate-cap-shared-by-five-lanes`), `model-health`'s per-route rest (it stays: it answers a different question).
