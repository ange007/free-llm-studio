---
id: free-llm-2026-11-04-a-per-model-429-leaves-no-hold
project: free-llm-studio
status: proposed
priority: P2
severity: moderate
source: measurement
estimate_h: 3
files: core/litellm/quota_gate.py, core/litellm/quota_state.py, tests/test_per_model_429_hold_2026_11_04.py
check: rig/slot-test <slot> tests/test_per_model_429_hold_2026_11_04.py
evidence:
  - "2026-11-04 (core S5 agent, spend log on LXC 104): gemini-3.7-flash and gemini-3.8-flash on lead-fb1 and lead-fb6 got about 35 Google 429s an hour with no hold line in the gateway log and nothing for them in holds.json; the 3.5-flash 429s of 11-03 on the direct `auto` group also left no hold line - not only fallback links."
  - "gemini-3.5-flash and gemini-3.6-flash share one 20-a-day quota at Google (the 429 on 3.5-flash names 3.6-flash's limit) while the gateway counts them as two models."
acceptance: "tests/test_per_model_429_hold_2026_11_04.py replays recorded 429 rows (fallback link and direct group) through the gateway's failure callback and shows a per-model hold written for each (60 s doubling to 900 s, or to the reset for a per-day 429), and a 429 whose message names another model's quota holds that model too; fails before the change and passes after it."
---

# A per-model 429 leaves no hold

The per-model hold after a 429 is the gate's first defence, and on 11-03/04 it did not engage for Google's flash models (evidence 1),
so rooms kept calling a model that answers 429 for the rest of its day. Find why the failure callback writes no hold for these rows and
make it write one; when a 429 names another model's quota, the hold covers the model whose quota it is (evidence 2).
