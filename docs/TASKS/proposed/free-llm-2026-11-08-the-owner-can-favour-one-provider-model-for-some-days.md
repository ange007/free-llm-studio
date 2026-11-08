---
id: free-llm-2026-11-08-the-owner-can-favour-one-provider-model-for-some-days
project: free-llm-studio
status: proposed
priority: P1
severity: major
source: owner-request
estimate_h: 6
depends_on: free-llm-2026-11-08-ide-clients-call-a-provider-model-by-name-past-the-lanes
files: core/litellm/modelplan/candidates.py, core/litellm/modelplan/write.py, core/litellm/gateway_store.py, tests/test_owner_favour_2026_11_08.py
check: rig/slot-test <slot> tests/test_owner_favour_2026_11_08.py
evidence:
  - "The planner places models by rating (core/litellm/modelplan/candidates.py:82 `best_rating`, :90 `tool_candidates`); a model with no public rating can enter a lane only through measured-rating auditions, which are slow and judge few models (docs/TASKS/proposed/free-llm-2026-11-05-measured-rating-spends-its-slots-on-models-it-cannot-judge.md: 8 verdicts of 41 models, 3 slots an hour)."
  - "Owner 2026-11-08: free 'anonymous' models (no rating yet) sometimes perform very well; the owner wants to give one `provider:model` priority for a set time (e.g. a few days)."
  - "Standing rule (docs/OPERATOR.md, 2026-11-04): secondary signals never outrank rating. An owner's explicit favour is not a signal: it is the owner's decision with an end date, and it is the one exception that rule must name."
acceptance: "tests/test_owner_favour_2026_11_08.py: an owner favour {provider:model, lanes or 'all', until} stored in the gateway store puts that deployment at the head of every named lane it passes the hard checks for (context window, tools, price class free), ahead of rated models, until `until`; after `until` (or when removed) the next plan is the one without it; a deployment that fails a hard check is not placed and the favour says why; the favour survives a gateway restart; at most one favour per lane at a time (a second one replaces the first and says so); fails before the change and passes after it."
---

# The owner can favour one provider's model for some days

Let the owner put a chosen `provider:model` at the head of the lanes for a fixed time, for a new free model that has no rating yet.

## What changes

1. `core/litellm/gateway_store.py`: a small `favours` record per lane: `{name, until, by, why, set_at}`; expired ones are ignored.
2. `core/litellm/modelplan/candidates.py`: before rating order, a live favour's deployment goes first in its lanes if it passes the hard
   checks; otherwise it is reported, not placed.
3. `core/litellm/modelplan/write.py`: the plan's notes say which lane carries a favour, until when, and the reason.
4. The panel (free-llm-studio, a follow-up task): set, see and remove a favour on the models page, choosing from the `provider:model`
   names of the task this depends on.
5. docs/OPERATOR.md: the one exception to "secondary signals never outrank rating".

## How to verify

`rig/slot-test <slot> tests/test_owner_favour_2026_11_08.py`; the planner goldens (`rig/core-pin` runs them) stay green.

## Out of scope

Paid models, measured-rating's own logic, room stickiness.
