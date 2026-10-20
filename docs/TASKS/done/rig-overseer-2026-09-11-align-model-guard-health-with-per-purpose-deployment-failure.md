---
id: rig-overseer-2026-09-11-align-model-guard-health-with-per-purpose-deployment-failure
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "Original (2026-09-11): 'Lanes: code ok, plan ok, review ok, usable: code,review,reasoning,plan' while
    'Block B: code 81 req 81 failed, plan 8 req 8 failed, review 7 req 7 failed' - guessed the guard was
    checking a shared `nvidia_nim` deployment instead of the purpose-specific ones actually serving traffic."
  - "Re-read `/usr/local/bin/model-guard` live, 2026-09-15 (`live_traffic()`, `rotate()`): the guard's real
    mechanism is documented in its own docstring - 'Real calls on this lane in the last LIVE_MINUTES ...
    Free, and better evidence than a probe: a lane carrying a room's steps is answering by definition.' The
    SQL groups by `coalesce(nullif(model_group,''), model)` - i.e. by the *lane* (`code`/`plan`/`review`),
    which already spans every deployment in that lane's fallback chain, not by one deployment. A lane is
    marked `ok` when `good >= 2 and good > bas` across the whole chain. This is deliberate, not a bug: a
    single dead deployment inside a chain that still resolves via fallback is, correctly, invisible to the
    caller."
  - "Live spend-log check, 2026-09-15 ~19:40 UTC, 24h window: `code` model_group - `openai/glm-5.3` 57 req
    57 failed (last failure 07:27:46 UTC, ~12h before this check), `nvidia_nim/z-ai/glm-5.3-flash` 33 req 2
    failed, `gemini/gemini-3.5-flash` 13 req 2 failed. `plan` and `review` model_groups: **zero** failures
    across every deployment in both chains today."
  - "`grep -n 'model_name: code' -A5 /etc/litellm/config.yaml` (live, 2026-09-15): the `code` lane's two
    live deployments are `openai/hy4-preview` (opencode.ai) and `nvidia_nim/z-ai/glm-5.3-flash`.
    `openai/glm-5.3` (the 57/57-failing model from the query above) is **not** one of them - it now
    appears only once in the whole file, under `plan-paid-fb2`. It was removed from the `code` chain
    sometime this morning; the timing matches its last-failure timestamp."
acceptance: "Superseded - see corrected finding below. `model-guard` reports health per lane by design, not
  per deployment, and the specific 100%-failing deployment cited for `code` is no longer in that lane's
  chain; `plan` and `review` show no failing deployment at all today."
generated_by: rig-overseer
proposed_on: 2026-09-11
closed_on: 2026-09-15
---

# Align model-guard health with per-purpose deployment failure rates

**Partly a misread of the design, partly already resolved.** Two separate things were true on 2026-09-11
and neither holds the same way today.

**The mechanism.** `model-guard` was guessed to be "checking the shared nvidia_nim deployment instead of
the purpose-specific routes". Reading `live_traffic()` and `rotate()` directly: it checks live traffic for
the *lane* (`model_group`, e.g. `code`), which litellm's own router already spans across every deployment
in that lane's fallback chain. A lane with two successes and more successes than failures over the last
`LIVE_MINUTES` is `ok` - deliberately, per the function's own docstring, because a room's real steps
answering *is* the evidence, and a request that fails on one deployment and succeeds on the next fallback
is a success from the caller's side. Per-deployment health (what the acceptance criterion asked for) is a
different, coarser-grained metric than what `model-guard` is built to report, and the code does not check
"the shared nvidia_nim deployment" specifically - that guess doesn't match what's in the file.

**The specific evidence.** On 2026-09-11, `code`/`plan`/`review` each had one dedicated deployment failing
100% while the lane read `ok`. Re-run today: `plan` and `review` have **zero** failures across every
deployment in their chains over the last 24h - whatever was 100%-failing for them on 2026-09-11 is gone.
`code` still shows one fully-failing deployment in the last 24h (`openai/glm-5.3`, 57/57), but its most
recent failure was ~12h before this check, and it is no longer part of the `code` model_name's fallback
chain in the live `config.yaml` - it was removed (now lives only under `plan-paid-fb2`), which lines up
with when its failures stopped. Nothing currently in the `code`/`plan`/`review` chains is failing 100% and
still receiving traffic.

No code change made - the design question this raised (should `model-guard` also expose per-deployment
failure counts, not just per-lane) is a real and reasonable one, but it is a feature request against a
working-as-designed tool, not a bug fix, and the evidence that prompted it has already cleared on its own.
If per-deployment observability is wanted, it belongs in `model-health`'s per-route breakdown
(`health.json`'s `routes` block already exists for this) rather than in `model-guard`, whose whole point is
the caller-visible lane verdict.
