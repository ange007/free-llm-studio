---
id: rig-model-2026-09-30-worker-harness-ab-openhands-opencode-goose
project: free-llm-studio
source: owner
severity: minor
evidence:
  - "58 rooms in 14 days, 35 ended badly; classes context-exhausted 13, review-loop 12, big-file 12,
    gave-up-early 8. The worker harness (OpenHands in the canvas) was never compared with another harness on
    the same model."
  - "OpenCode (the most-starred open-source coding agent) and Goose (Apache 2.0, Linux Foundation) run on any
    OpenAI-compatible endpoint, so they can use our gateway lanes unchanged."
acceptance: "Analysis with a bounded trial, after s1-s3 are live: (1) pick 3 tasks that failed in the canvas;
  (2) run each on the same lane and the same deployment in OpenHands, OpenCode and Goose, in a test slot, with
  the same task text and the same tests; (3) record commits, tests green, tokens spent, rounds and the
  room-failures class; (4) state whether the harness or the model is the bigger factor, with the numbers;
  (5) no change to the canvas unless one harness is clearly better on all three."
generated_by: owner
proposed_on: 2026-09-30
priority: P2
estimate_h: 8
triage: "A/B experiment, nothing implemented; low priority (2026-10-13)"
---

# Worker harness A/B: OpenHands, OpenCode, Goose

Tells whether a weak model does better in another agent loop, before anyone spends weeks replacing one.
