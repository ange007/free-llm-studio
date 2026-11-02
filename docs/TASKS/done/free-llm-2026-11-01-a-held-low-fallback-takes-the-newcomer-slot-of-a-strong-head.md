---
id: free-llm-2026-11-01-a-held-low-fallback-takes-the-newcomer-slot-of-a-strong-head
project: free-llm
priority: P2
evidence:
  - "2026-10-31 planner run on 104 (core e0644a1 / cf3e38a read-only --apply): plan_gate.hold_members let a live fallback still inside its dwell (nano-omni, rated 17.5, 3 measured calls) take the slot of the only newcomer, which was the head candidate Qwen3.8-27B (rated 78.2); hold_head then compared the slow head step-5-preview against nano-omni, not against Qwen."
  - "Strong lane head step-5-preview: p50 62 s, p90 275 s (spend log, 6 h, 2026-10-31); Qwen routes answered strong at ~35 s on average over 7 days."
  - "Capacity: the hetzner key serving Qwen allows 10 requests a minute across 11 lanes; Qwen was marked resting (10-30 16:38) and failing on strong (10-31 03:13 UTC) when it led code and strong together."
acceptance: "(1) hold_members never lets a held member below the lane's rating floor displace a newcomer that may lead; the head comparison sees the best newcomer; a test with the measured case; (2) the plan output shows, per lane, the head candidates compared and why the head held; (3) a separate note in the plan when a lane's best head is limited by a provider's shared request rate (rpm across lanes), naming the provider and its measured busiest minute, so the owner can decide on capacity."
status: done
outcome: "core/litellm/plan_gate.py:89-93 hold_members lets only the live head take a head slot back, a held fallback under the floor no longer displaces a newcomer; tests core/tests/held-fallback-takes-no-head-slot.py and hold-member-identity.py; landed in 7e1f3c0d (core: pin 63d0a5e2). Triage 2026-11-02."
---

# A held low fallback takes the newcomer slot of a strong head

When the strong lane's head is reconsidered, a low-rated fallback still inside its dwell occupies the newcomer slot, so the slow head is
compared with it instead of with the strong newcomer. Fix the hold so a member under the floor never displaces a newcomer that may lead,
and make the plan say when a lane's best head is held back by a provider's shared request rate.
