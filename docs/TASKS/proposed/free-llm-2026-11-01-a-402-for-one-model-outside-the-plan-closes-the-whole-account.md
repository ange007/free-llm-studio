---
id: free-llm-2026-11-01-a-402-for-one-model-outside-the-plan-closes-the-whole-account
project: free-llm
status: proposed
priority: P2
severity: moderate
source: measurement
estimate_h: 3
files: litellm/quota_gate.py, tests/model-outside-plan-402.py
check: python3 tests/model-outside-plan-402.py
evidence:
  - "Ollama Cloud was added from the panel on 2026-11-01 01:12 EET (key set, route check HTTP 200, 23 models rated); model-plan made ollama_cloud kimi-k3 the head of review-static"
  - "Within 4 minutes the gateway journal says: 'quota_gate: ollama_cloud is out of the candidate lists until 2026-11-01 05:14 UTC - HTTP 402, an allowance spent (reset unknown: asked again every 6 h)'; the next plan has no ollama_cloud in its catalogue at all"
  - "Direct probe 2026-11-01 01:40 EET with the same key: kimi-k3 and glm-5.3 -> HTTP 402 'this model is not included in your free usage, add usage credits ... Try gemma4:31b-cloud, which is in the Free plan'; gpt-oss:20b -> HTTP 200. The account is fine; two models are outside its plan"
  - "litellm/quota_gate.py:249 is where an unexplained 402 becomes a whole-account hold re-asked every 6 h"
acceptance: "A new script test tests/model-outside-plan-402.py feeds quota_gate a 402 whose message says the model is not included in the plan and asserts the model is held (refused for that account) while the account stays in the candidate lists, and that a 402 saying the balance or allowance is spent still holds the whole account; it fails before the change and passes after it, and tests/identity-corpus.py stays green."
---

# A 402 for one model outside the plan closes the whole account

A provider answered 402 for two models its free plan does not include, and the quota gate took the whole account out of every lane
for 6 h (evidence 2, 3), including the models the plan does include. The planner then made a model nobody can call the head of a lane
(evidence 1).

## What changes

1. `tests/model-outside-plan-402.py` (new): drive the quota gate's 402 handling with two answers - "this model is not included in your
   free usage ..." and "API budget exhausted" - and assert the first holds only that model, the second the account.
2. `litellm/quota_gate.py` (around :249): tell a model-scoped 402 from an account-scoped one by the answer's words (the model is "not
   included" / "not available on this plan" for that model), record the model-scoped one as a refusal of that model on that account
   (the store the planner already reads for refused routes), and leave the account open.
3. No provider names in code: the rule reads the answer, not who sent it.

## How to verify

`python3 tests/model-outside-plan-402.py`: red before, green after. `python3 tests/identity-corpus.py` stays green.

## Out of scope

Which Ollama Cloud models the planner should use; the refusal store's format; other HTTP codes.
