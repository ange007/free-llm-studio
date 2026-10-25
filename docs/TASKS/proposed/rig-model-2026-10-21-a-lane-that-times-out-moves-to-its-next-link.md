---
id: rig-model-2026-10-21-a-lane-that-times-out-moves-to-its-next-link
project: free-llm-studio
source: operator
severity: major
priority: P2
estimate_h: 3
depends_on: []
evidence:
  - "e13dab9e (pie-js-32-s3, 2026-10-20 20:02-20:51 UTC) stalled about 50 minutes: 12 gateway timeouts at 270 s plus 2 ContextWindowExceededError on Qwen3.8-27B; 6a431499 stalled about 30 minutes (8 timeouts, 00:14-00:43). The lane ladder kept retrying the same slow model group."
  - "step-5-preview served ~70% of room calls in the window; a575fcac's 'strong' step was refused by the ladder as the same model it already ran on."
  - "bf193345 ended 'finished, 0 commits' after north-mini-code:free wrote a tool call as plain text."
acceptance: "(1) Two consecutive timeouts (or one context-window error) on a lane's head within a room move that room's calls to the lane's next link for a cool-down, from data (gateway cooldown / lane_wait), not a per-model rule. (2) A context-window error is not retried on the same deployment with the same prompt. (3) A model that answers a tool turn with tool-call text instead of a tool call is counted (per model) and demoted for tool lanes after a threshold. (4) Tests; a read of the stall minutes per room before/after."
generated_by: operator
proposed_on: 2026-10-21
---

# A lane that times out moves to its next link

Rooms stalled 30-50 minutes on repeated 270 s timeouts and context-window errors on the same model group, while the lane had other links.
