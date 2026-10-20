---
id: rig-model-2026-10-11-the-condense-lane-is-sized-for-a-summary-a-third-of-the-real-one
project: free-llm
source: measurement
severity: high
evidence:
  - "devtools-stacks/litellm/model-plan DEFAULT_TIERS['condense'] asks request_tokens 4000, and its comment says the canvas condenser sends '1.5-3.5k tokens'."
  - "Gateway journal on 104, 2026-10-11 00:00-12:00: every condense overflow line is a canvas summary of 7822-11102 tokens ('Max Input Tokens=6000, Got=9699. Received Model Group=condense-fb4'); 638 condense refusals that day."
  - "/etc/litellm/config.running.yaml on 104: of the eight condense links, five have max_input_tokens 6000/6144 (condense-fb1, fb3, fb4, fb5, fb7). The three that fit were refusing that day: the head (nvidia_nim glm-5.3) gave 429, fb2 (codestral) 'Daily token quota exceeded', and fb6 was exhausted."
  - "Canvas 109, room 95f97f28: 'Condenser token limit exceeded: total_tokens=47721 events=93' at 10:40:35, 11:26:29 and 11:39:04. Each was followed by no event until the stall guard interrupted. 'Hard context reset summarization failed ... No deployments available ... model=condense' at 11:07, 11:14, 11:21, 11:26, 11:28 and 11:39."
acceptance: "After a model-plan run on 104, every link of the written condense chain has a window that holds the measured canvas summary size (the largest 'Got=' for condense over the last 24 h, or a value derived from room-window.json's condenser_ceiling, never a hand-typed number). Over the next 24 h the gateway journal has no 'Max Input Tokens=... Received Model Group=condense' line, and the canvas log has no '[rig] condenser fallback: ... could not summarise' line caused by a window refusal."
generated_by: measurement
proposed_on: 2026-10-11
---

# The condense lane is sized for a summary a third of the real one

## Why
The canvas condenser summarises half of a room's view once the room passes its 45k ceiling. That request is
7.8-11.1k tokens (measured on 104 on 2026-10-11). The planner sizes `condense` at 4000 tokens, so it fills the
chain with 6k-window models that refuse every canvas summary. When the few large links are rate-limited, no link
can serve the call. Before commit 9f69221e (archive: «fix: a condense lane that cannot summarise no longer blocks a room…») this kept a room silent for about an hour per condensation (95f97f28,
2026-10-11). Since that commit, the canvas falls back to the room's own model after one lane try. Rooms no longer
stall, but every summary now costs a room-lane call, which is exactly what the lane exists to avoid
(rig-canvas-2026-10-04-the-weakest-model-decides-what-the-room-remembers).

## What changes
1. `condense`'s request size comes from data, like the room lanes' `room_window(pol)`. Two options: a share of
   `room-window.json`'s `condenser_ceiling`, or the measured summary size from the spend log. Either way, no
   typed constant and no named provider.
2. If small, fast calls (scouts, splits, commit messages) still want 6k models, they get their own small lane,
   or the condense chain keeps the small links behind the ones that fit. The canvas condenser must never be routed
   to a link that cannot hold it.
3. Fix the comment at model-plan's DEFAULT_TIERS so it states the measured size.

## Out of scope
- The canvas-side fallback (done in 9f69221e (archive: «fix: a condense lane that cannot summarise no longer blocks a room…»); keep it as the safety net).

## Depends on
None.
