---
id: rig-overseer-2026-09-13-investigate-review-lane-degradation-despite-ok-status
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "Original (2026-09-13): 'review ok 6.4s openrouter/inclusionai/ling-3.0-flash-fin:free 62 live calls,
    26 failed' and 'Block B: openrouter/inclusionai/ling-3.0-flash-fin:free 216 req, 9 failed'."
  - "Full-day spend-log query, run 2026-09-15 ~19:40 UTC, for every model_group/model pair ever served by
    `openrouter/inclusionai/ling-3.0-flash-fin:free`: the `review` model_group (the lane's primary head)
    served 212 req / 81 failed (38%) through 2026-09-13 23:30:36 UTC, and has not used that deployment
    since - the lane moved on before this file was even written."
  - "`grep -n flash-fin /etc/litellm/config.yaml` (live gateway, 2026-09-15): zero matches. The deployment
    is not present anywhere in the live router config."
  - "`/etc/litellm/providers.yaml`, `agent_unfit.ling-3.0-flash` entry (dated 2026-09-15, citing
    `rig-model-2026-09-15-the-only-lane-standing-was-never-in-agent-unfit`): denies the whole
    `ling-3.0-flash*` family by name match, explicitly because 'OpenRouter rotated the same lane's head to
    the unmeasured sibling ling-3.0-flash-vl:free within the hour, and ling-3.0-flash-fin:free was
    separately seen serving `code` on 2026-09-13 (rig-model-02) - three ids behind one lane inside a week.'"
  - "Spend log confirms the family was still reachable as a fallback (not the head) as late as 2026-09-15
    16:43 UTC (`reasoning-fb3`, 0 failures there) before disappearing from config entirely - consistent
    with the deny rule above being applied and a replan removing it fleet-wide this evening."
acceptance: "Superseded - see corrected finding below. openrouter/inclusionai/ling-3.0-flash-fin:free (and
  the rest of the ling-3.0-flash family) is removed from every lane's fallback chain as of 2026-09-15,
  which satisfies the 'fails over to a healthy deployment' branch of the original acceptance by removing
  the unhealthy one outright."
generated_by: rig-overseer
proposed_on: 2026-09-13
closed_on: 2026-09-15
---

# Investigate review lane degradation despite ok status

**Already fixed, same day as this re-check.** The specific deployment named,
`openrouter/inclusionai/ling-3.0-flash-fin:free`, stopped being `review`'s primary head the same night this
digest was generated (last served that lane 2026-09-13 23:30 UTC) and, as of this evening
(2026-09-15), is gone from `config.yaml` entirely - not just demoted. `providers.yaml` carries a fresh
`agent_unfit` deny rule for the whole `ling-3.0-flash` model family, added today and citing this exact
deployment by name (`rig-model-2026-09-15-the-only-lane-standing-was-never-in-agent-unfit`,
`rig-model-2026-09-15-the-fleet-is-not-spent-while-one-weak-lane-still-answers`): a room burned its full
300-iteration budget on a sibling of this same lane with zero successful edits, and the investigation
traced the family across three rotated OpenRouter ids in one week, including this one serving `code` on
2026-09-13.

The original question - why did `model-guard` mark `review` `ok` while its head deployment failed 38-42% of
live calls? - is the same lane-vs-deployment aggregation already answered in
`rig-overseer-2026-09-11-align-model-guard-health-with-per-purpose-deployment-failure.md` (closed today,
same pass): `model-guard` reads lane-level live traffic, which was still net-positive because the lane's
other fallback deployments picked up the slack. That's a design answer, not a bug in this file's specific
claim. The deployment itself is now denied fleet-wide, which is a stronger outcome than "review lane pauses
or fails over" - it can no longer be selected by any lane at all.

No code change made here - the fix landed earlier today via the two `rig-model-2026-09-15-*` tasks above.
