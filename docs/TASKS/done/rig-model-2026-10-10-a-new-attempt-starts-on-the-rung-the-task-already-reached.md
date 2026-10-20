---
id: rig-model-2026-10-10-a-new-attempt-starts-on-the-rung-the-task-already-reached
project: free-llm
source: measurement
severity: medium
evidence:
  - "pie-js-24-s15: rejected rooms by author model - nemotron-3-super 4 (96a5463c..491e5264, same blockers: async render, placeholder prepare(), prepare signature), Qwen3.8-27B 1 (df7e807b broke sticker files), unknown 1. pie-js-24-s18: nemotron 1, Qwen 1, kimi-k3 2 (one on `strong`), each attempt opened on `first_rung_lane` from the task file alone."
  - "a1f3492c (vicus-e2e-60): the same 3 findings for 4 review rounds on `strong` and then `last-chance` - the ladder reached the top and the findings stood, so the task itself, not the lane, is the problem there."
  - "880cacb2 -> 5e70572b (pie-js-25-s1): author gemini-3.5-flash-lite on `code`; 2 review rounds, findings valid (missing `describe` import, then a placeholder `expect(true).toBe(true)`); the fix round went to a clean-round heir on `code` again."
acceptance: "A dispatch of a task whose earlier rooms its review rejected starts on the rung those rooms reached (`model_ladder`/`model_failures` of the newest rejected room, through `ladder.pick_lane`), never below it; the panel says which rung and why. No gateway allocation change: the rung is chosen among lanes the gateway already serves."
generated_by: rig-triage
proposed_on: 2026-10-10
---

# A new attempt starts on the rung the task already reached

Commit da632a78 (archive: «fix: a task's review state follows the task - heirs keep the budget…») makes a ceiling heir keep the ladder, and holds a task after three rejected rooms. A fresh dispatch
still starts on the task file's first rung, so a task that failed twice on `code` gets a third room on `code`. The
ladder decision should read the task's record, not only the task file. Whether the lanes themselves are too weak is
the gateway wave's question; the numbers above are for it.
