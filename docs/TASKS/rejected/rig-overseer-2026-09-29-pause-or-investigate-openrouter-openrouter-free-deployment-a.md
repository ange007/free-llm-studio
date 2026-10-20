---
id: rig-overseer-2026-09-29-pause-or-investigate-openrouter-openrouter-free-deployment-a
project: free-llm
source: rig-overseer
severity: minor
evidence:
  - "BLOCK B: openrouter/openrouter/free 15 req 11 failed usd 0.000000"
  - "ROUTES: 12 answering, 0 resting (snapshot 3.1 min old)"
acceptance: "The deployment is either paused, removed from the pool, or a guard rule is added to auto-pause deployments exceeding 50% failure rate over 10+ requests."
generated_by: rig-overseer
proposed_on: 2026-09-29
status: rejected
closed_on: 2026-10-18
triage: "Already implemented. model-health rests a route on the lower Wilson bound of its broken fraction against a floor, with a window that widens per route until it has evidence and MIN_ATTEMPTS=12 (litellm/model-health docstring 'Resting, with a sample big enough to mean something'; health.json carries rests_today and factor per route); the draft asks for exactly that rule. 15 requests with 11 failed on one free route is inside it. openrouter/free is no lane head (see rig-overseer-2026-09-27-split-code-and-plan-lanes-off-the-shared-openrouter-free-dep) (2026-10-18)"
---

# Pause or investigate openrouter/openrouter/free deployment after 73% failure rate

The openrouter/openrouter/free deployment failed 11 of 15 requests (73%) but remains in the routing pool (12 answering, 0 resting). No guard action is visible in the digest. While free-tier failures are expected, a 73% rate on a deployment with 15 requests warrants at least a probe or pause to avoid routing real work to a broken endpoint.

> A draft, not a task. `rig-overseer`'s daily advisory pass wrote this from the digest of
> 2026-09-29; no mechanism on this rig reads `docs/TASKS/proposed/`, so nothing will pick
> it up. If it is real, a person moves it into `docs/TASKS/` - and should check its
> numbers first, because an LLM wrote the reasoning above from a digest, not from the
> system itself.

> Seen again on 2026-10-07 - this is pass 1 that has reported the same fault.

## Closed 2026-10-18 (triage): already implemented: model-health rests a failing route

Already implemented. model-health rests a route on the lower Wilson bound of its broken fraction against a floor, with a window that widens per route until it has evidence and MIN_ATTEMPTS=12 (litellm/model-health docstring 'Resting, with a sample big enough to mean something'; health.json carries rests_today and factor per route); the draft asks for exactly that rule. 15 requests with 11 failed on one free route is inside it. openrouter/free is no lane head (see rig-overseer-2026-09-27-split-code-and-plan-lanes-off-the-shared-openrouter-free-dep)
