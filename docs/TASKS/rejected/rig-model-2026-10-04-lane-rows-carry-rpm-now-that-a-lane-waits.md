---
id: rig-model-2026-10-04-lane-rows-carry-rpm-now-that-a-lane-waits
project: free-llm
source: operator
severity: minor
status: proposed
depends_on: [rig-model-2026-10-04-gateway-p2-an-exhausted-lane-waits-for-its-earliest-return]
evidence:
  - "Owner decision 2026-10-04: rpm is limited at two levels (provider, shared by all of its models AND LANES; model), 0 = no
    limit, the smaller wins, and a model at its limit is not offered by the router while lane_wait waits. model-plan
    share_account_rates still POPS rpm from every lane row ('lanes uncapped'), so the provider limit is enforced for the by-name
    groups only: lanes spend the shared budget without being held to it."
  - "The comment that justifies it (2026-09-14) says a single-deployment lane group at its rpm 'empties the group and returns a
    hard 429 instead of walking the chain (14 of 14 requests refused)'. Measured 2026-10-04 on the real litellm 1.99.0
    (tests/test_gateway_no_stall_router.py, test_a_link_at_its_rpm_is_not_offered...): with the fallbacks configured, a head at
    its rpm is skipped and the request is answered by the next link, and when every link is at its rpm the request waits for the
    window under lane_wait and is answered. The premise no longer holds with fallbacks and lane_wait."
  - "Today the new arithmetic changes nothing on live data: old and new share_account_rates gave identical rpm on all 90 live
    rows and per_minute_limits on all 1,223 catalogue routes (2026-10-04, copy of the live config / providers.yaml / usage.json)."
acceptance: "(1) a switch in providers.yaml (lane_rpm: true, off by default) makes share_account_rates give lane rows their share
  of the pool instead of popping rpm; (2) canary on ONE lane for a day: caller-visible 429s per hour (llm-stats --stall) not
  above the 2.3% baseline, lane_wait waited / gave-up counts, and the provider's 429 share for the lane's pool falls; (3) the
  tier 1b scenario (a lane of single-deployment rows at their rpm) stays green; (4) if the canary is worse, the switch goes back
  to false and nothing else changes."
generated_by: claude
proposed_on: 2026-10-04
priority: P2
estimate_h: 3
triage: "`lane_rpm` absent in devtools-stacks; `share_account_rates` in modelplan/limits.py, write.py:440 (2026-10-13)"
---

# Lane rows carry their rpm share now that a lane waits for its earliest return

## What to do

Add the switch and the share (acceptance 1), canary one lane, decide on the numbers.

## Risk

A lane's share is its measured fraction of the pool, floored at an equal share: a busy lane gets a large share but a burst can
still saturate it; then `lane_wait` backs off (2/4/8/15/30 s) and polls until the minute window frees. That is the intended
behaviour, but it turns a provider 429 into a router-side wait, so measure before widening.

## Rollback

`lane_rpm: false` (or remove the key) and `model-plan --apply --write`.
