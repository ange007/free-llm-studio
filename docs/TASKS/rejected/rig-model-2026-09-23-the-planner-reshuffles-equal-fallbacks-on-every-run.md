---
id: rig-model-2026-09-23-the-planner-reshuffles-equal-fallbacks-on-every-run
project: free-llm
source: measurement
severity: major
evidence:
  - "/etc/litellm git snapshots, 2026-09-16..23: 259 changes to config.yaml. Under the digest that
    `litellm-reload` uses since 2026-09-23 (parsed YAML, rpm/tpm split off), 246 of them are hard changes
    and would restart the proxy."
  - "Many of those are the same chain in a different order. Restart at 2026-09-16 12:24: `code-fb4`,
    `code-fb5`, `reasoning-fb5`, `reasoning-fb6` and `review-fb4` swapped `ling-3.0-flash-vl:free` and
    `ling-3.0-flash-sante:free`. Restart at 14:25 swapped them back. The same thing happened at 02:47.
    `bulk` and `fast` rotated their whole chains at 10:53, 12:54 and 13:25."
  - "`model-plan` is the only writer, and it runs on every caller's pass (daily-cap, guard, repair,
    opencode-usage, autoroute). So any pass that re-plans for an unrelated reason also carries a reshuffle,
    and the reshuffle is what makes the file change."
  - "`provider_rate_shares` rewrites per-deployment rpm/tpm from the day's traffic on every run. 13 of
    the 259 changes were only that. Since 2026-09-23 `litellm-reload` holds those changes for up to 6 h
    rather than restarting for them."
acceptance: "Two back-to-back `model-plan --apply --write` runs with no change to the policy, the catalogue
  or health produce byte-identical config.yaml. Over 24 h of live running, `litellm-reload-why` shows no
  restart whose only config delta is a fallback reorder among the same set of routes."
generated_by: measurement
proposed_on: 2026-09-23
---

# The planner reshuffles equal fallbacks on every run

Ties between candidates are broken by values that change between runs: latency, the current health
sample, and `simple-shuffle` weights. So a chain made of near-equal free models comes out in a different
order on every run, and every run restarts the gateway. That restart costs about 100 s of downtime
(p50 87 s drain + about 15 s startup) to swap two fallbacks that were equivalent.

The fix belongs in `model-plan`. That file was being edited by another agent (local-lane num_ctx) when
this was measured, so it is filed here and not patched. Two options:

- Hysteresis: keep the previous order unless the new candidate is better by a margin.
- A stable tie-break: sort equal candidates by route name.

## Progress 2026-09-23 (rig/.agent-lanes-survive-one-provider.py, model-plan md5 5d805df4)

Two changes aimed at this task went in with the provider-diversity work:

- **One nondeterminism source removed.** `big_for()` looped over a `set` of sibling providers
  (`openrouter-free` / `openrouter`) and returned the first record it found. Set order follows the
  process's hash seed, so an OpenRouter route's tool verdict, and with it its place in the chain, could
  differ between two runs that had identical inputs. The ling-3.0-flash-vl/-sante swaps quoted above
  are both `openrouter-free` routes with records under both names. The records are now merged in a fixed
  order.
- **Stable tie-break with hysteresis.** Every sort that orders candidates now uses
  `stable_key()`: the score in 0.01 buckets, then the route's position in the live chain for that lane,
  then provider and id. Near-equal candidates keep the order the gateway already runs.

Measured: after one `model-plan --apply --write` (config md5 d3e6d2f3), a second back-to-back
`--apply --write` printed `Difference: 0 lines`, left the md5 unchanged, and did not restart the proxy
(query-engine age kept running). That covers the first half of the acceptance. The 24 h `litellm-reload-why`
check has not been run yet. Leave this task open until that check is done: a probe latency that crosses a
0.01 bucket boundary can still reorder links, and that is real data, not a tie.

## Closed 2026-10-13 (triage): merged into rig-model-2026-10-11-model-plan-rewrites-the-lane-membership-about-once-an-hour

Every requirement and acceptance item was carried to the target under `## Merged from rig-model-2026-09-23-the-planner-reshuffles-equal-fallbacks-on-every-run.md (2026-10-13)`.
