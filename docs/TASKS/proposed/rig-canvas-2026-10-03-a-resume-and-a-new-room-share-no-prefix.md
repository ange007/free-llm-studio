---
id: rig-canvas-2026-10-03-a-resume-and-a-new-room-share-no-prefix
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "Room 69f6fdf6 events: SystemPromptEvent 00004 (2026-09-30T18:14) and 01014 (2026-10-01T12:13) have the same
    system_prompt hash (b19b7026) but different tools hashes (a84476c6 vs 9c867ff7: the vision tool's description
    differs) and different dynamic_context (67 085 vs 67 096 chars: the last section reads `time is:
    2026-09-30T18:14` in the first and `2026-09-30T18:14:04.430629Z` in the second)."
  - "Tool descriptions embed the room's worktree path (`/workspace/.worktrees/<cid>/<project>`), and dynamic_context
    holds the repo context, skills and the time, so two rooms share only the ~17k-char system prompt (~4k tokens)."
  - "Cost bounded: ~30 rooms in 3 days, one cold prefix each, plus one per resume; under 1% of 315M prompt tokens.
    Inside a room the prefix is stable (see the Outcome of rig-model-2026-09-30-more-capacity-from-the-providers-we-already-have)."
acceptance: "A resume of a room leaves the system prompt, tools and dynamic_context byte-equal to the first
  SystemPromptEvent (or does not write a second one), and the room path moves out of the tool text into the user
  message, shown by hashing both events in a resumed room; only worth doing if a measured cold-start share
  exceeds 1% of a day's prompt tokens."
generated_by: measurement
proposed_on: 2026-10-03
priority: P2
estimate_h: 1.5
triage: "own measurement says under 1% of prompt tokens; do only if cold-start share exceeds 1% (2026-10-13)"
---

# A resume and a new room share no prefix

See the evidence. Low priority: measured under 1% of prompt tokens. Do it together with any change to how the
room's agent settings are built, not on its own.
