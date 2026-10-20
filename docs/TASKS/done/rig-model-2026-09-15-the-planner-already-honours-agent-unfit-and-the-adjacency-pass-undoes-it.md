---
id: rig-model-2026-09-15-the-planner-already-honours-agent-unfit-and-the-adjacency-pass-undoes-it
project: free-llm
source: measurement
severity: minor
evidence:
  - "The premise this task was filed under - `model-plan` does not read `agent_unfit` at all, so unfit
    models are planned into the agent chains unchecked - is false, and the measurement that disproves it is
    the very command proposed as the fix's proof. `model-plan --check` on the gateway (LXC 104,
    192.168.1.162, 2026-09-15) prints, unprompted, on every one of the four agent lanes:
    ``   `inclusionai/ling-3.0-flash-sante:f` moved below the fit models: agent_unfit `ling-3.0-flash` -
    answers a probe fine and cannot carry an agent loop - room a82e6190 ...`` (`plan` prints it twice, once
    per sibling). The premise was independently re-checked by the task's author before the fix was
    authorised."
  - "`model-plan` reads `agent_unfit` in four distinct places, not zero: `unfit_reason()` matches it by
    substring exactly as the policy is written (model-plan:1523-1529); `demote_unfit()` sorts unfit
    candidates to the bottom of an agent lane's chain (model-plan:1599-1623, called at model-plan:2668);
    `one_head_per_provider()`'s inner `leadable()` refuses to promote an unfit model into a head
    (model-plan:1579-1584); and the `pin_head` handler refuses a pin whose model is unfit
    (model-plan:2281-2284 and model-plan:2841-2844)."
  - "The tier-scope question is already answered in the source, deliberately and in a comment.
    `AGENT_LANES = (\"code\", \"plan\", \"review\", \"reasoning\")` at model-plan:1520, directly under
    model-plan:1518-1519: `# The lanes an agent runs a loop on. \\`fast\\` and \\`bulk\\` are deliberately
    absent: a model that abandons a hundred-step task is still the right one for a title or a bulk pass.`
    `policy-drift` states the same rule independently at policy-drift:87. The live layout obeys it: the
    `fast` lane is *led* by `mistral/codestral-2508` and `bulk` carries `codestral` twice plus
    `ling-3.0-flash-vl` - all `agent_unfit`, all correct where they are. `plan-paid` is also outside
    `AGENT_LANES` and carries no unfit model, so nothing was measured to force that question."
  - "The eight reported positions reproduce exactly, and all eight are in a tail - which is `demote_unfit`'s
    designed output (`return fit + unfit`, model-plan:1623), not an absence of it. Resolving
    `router_settings.fallbacks` through `model_list` in the live `/etc/litellm/config.yaml`: `code` links
    5,6 of 7 -> ling-3.0-flash-fin/-sante; `review` links 5,6 of 7 -> -fin/-sante; `reasoning` links 6,7 of
    8 -> -sante/-fin; `plan` links 3 and 5 of 6 -> -sante/-vl. Live `agent_unfit` is `['ministral-8b',
    'codestral', 'nemotron-3-nano-omni', 'ling-3.0-flash']`. All three files involved were byte-identical to
    their committed copies before the fix (md5 `6377e815d3925225131bd6bbf55ecc78` model-plan,
    `9830f4b5bbde7b42a7b6c5211df98b66` model-guard, `b88cf2ff04802d7bf4fa236f11d2f649` providers.yaml)."
  - "The actual defect, and the only one: the *second* `spread_providers` pass at model-plan:2670 runs after
    `demote_unfit` at model-plan:2668 and knows about providers but nothing about fitness, so it can lift an
    unfit link back above a fit one. Measured by instrumenting a throwaway copy of the planner (never
    installed) to print the chain after each of the four ordering passes, `--check`, live config - the
    `review` lane: `after-demote   glm-5.3-flash | nemotron-3-super | laguna-s-2.1 | deepseek-v4.1-flash |
    gpt-5.6-luna | UNFIT:ling-3.0-flash` then `after-spread-2 glm-5.3-flash | laguna-s-2.1 | nemotron-3-super
    | deepseek-v4.1-flash | UNFIT:ling-3.0-flash | gpt-5.6-luna`. The unfit model moved from last to fifth,
    above a fit model, because positions 3 and 5 were both opencode-go and the only non-opencode-go
    candidate left in the pool was the unfit one. The live `plan` chain showed the same fingerprint from an
    earlier planning pass: link 3 `ling-3.0-flash-sante:free` (unfit) while link 4 was `openai/mimo-v2-omni`
    (fit) - one unfit-above-fit position across the four agent lanes."
  - "Excluding `agent_unfit` models from the agent lanes' candidate pool - the change originally asked for,
    applied fairly at `chain_for()` entry so the builder can backfill - was measured on a throwaway copy
    (never installed) and is a regression on both axes the request named. Chain lengths, baseline ->
    excluded: `reasoning` 5 -> 5, `code` 6 -> 5, `plan` 5 -> 4, `review` 6 -> 5. Against the configured
    `chain_depth: 6` (providers.yaml:463) the baseline already met depth on only two lanes; exclusion takes
    all four below it. It also perturbs head selection, because the passes are coupled through
    `HEADS_TAKEN` and `BOOKED`: `plan`'s head goes from `mimo-v2.5-pro` (opencode-go, score 0.89, reasoning
    quality 90%) to `poolside/laguna-s-2.1:free` (openrouter-free, score 0.34, overall quality 18%), and
    `reasoning`'s head moves from the free `nvidia_nim/z-ai/glm-5.3-flash` (score 0.77) onto the paid
    opencode-go subscription (`glm-5.3`, score 0.42). This option is closed, not deferred."
  - "There is nothing to backfill with, which is why exclusion shortens rather than substitutes. `--check`
    reports 20 models passing the conditions for `code`/`review`/`reasoning` and 34 for `plan`, but the
    builder's own rejection lines account for the rest: the gemini family is out on `250000 tokens/min - 3
    of our steps need 300000`, the opencode-go models on `0 requests/day, and the primary needs 35/40`,
    `deepseek-v4.1-flash` and `gpt-5.6-luna` go `to the tail, after the local one: does not answer at 30k,
    or answers wrongly`, one position per lane is dropped for `midchain_unsafe google`, and `qwen3:4b` is
    excluded from every agent lane because `the local model cannot call tools`."
  - "The fix shipped as `rig/.planner-adjacency-keeps-unfit-below-fit.py`: `spread_providers` takes an
    optional `pol`, and while any candidate outside `agent_unfit` remains in the pool only those are
    considered for the next position. Every row is still emitted exactly once - a reorder, never a
    truncation. Only the last of the two calls passes `pol`; the first stays fitness-blind because it runs
    before `demote_unfit` has established any order to preserve, and those passes book providers globally
    through `HEADS_TAKEN`/`BOOKED`, so disturbing them moves heads on other lanes. Deploy discipline: live
    md5 asserted equal to the committed pre-change `6377e815d3925225131bd6bbf55ecc78` first, the built
    content asserted to contain both change markers and to differ from what was installed, `ast.parse`
    before writing, mode preserved through `os.chmod` and an atomic `os.replace`, backup left at
    `/usr/local/bin/model-plan.bak-unfit-stays-below-fit` (md5 `6377e815...`, the pre-change content). Re-run
    is idempotent: it exits 0 with `the last adjacency pass already keeps unfit links below fit ones`."
  - "Proved live. Same-moment control, `model-plan --check` immediately before and immediately after the
    install (same cached probe data, so this isolates the change from the day's drift): chain lengths
    identical on all four lanes - `reasoning` 4 -> 4, `code` 5 -> 5, `plan` 4 -> 4, `review` 5 -> 5 - with
    only `review`'s order changing, from `... deepseek-v4.1-flash | UNFIT:ling-3.0-flash-sante | gpt-5.6-luna`
    to `... deepseek-v4.1-flash | gpt-5.6-luna | UNFIT:ling-3.0-flash-sante`."
  - "Then `model-plan --apply --write` for real (which forces `--verify`, so every choice was re-probed
    live), proxy restart ok. Re-resolving all four agent lanes from `router_settings.fallbacks` through
    `model_list`, before -> after: `code` 7 -> 7 links, `plan` 6 -> 6, `review` 7 -> 7, `reasoning` 8 -> 8 -
    no lane got shorter - and unfit-above-fit positions across the four lanes 1 -> 0. `plan`'s pattern went
    `...U.U` -> `....UU`: `openai/mimo-v2-omni` moved up from link 4 to link 3 and
    `openrouter/inclusionai/ling-3.0-flash-sante:free` down from link 3 to link 4, leaving both unfit
    entries contiguous at the tail. Gateway healthy afterwards: `/health/liveliness` 200,
    `/health/readiness` 200, `litellm.service` active."
acceptance: "Met. The final `spread_providers` pass at model-plan:2670 can no longer place an `agent_unfit`
  model above a fit one; a same-moment control `model-plan --check` before and after the install shows
  identical chain lengths on all four agent lanes with only the defective `review` ordering changed; a real
  `--apply --write` followed by re-resolving `router_settings.fallbacks` through `model_list` shows every
  agent lane the same length as before (code 7, plan 6, review 7, reasoning 8) and unfit-above-fit positions
  down from 1 to 0; the gateway answers 200 on liveliness and readiness. Explicitly out of scope and closed
  by measurement rather than deferred: removing `agent_unfit` models from agent-lane chains altogether."
generated_by: measurement
proposed_on: 2026-09-15
completed_on: 2026-09-15
---

# The planner was already doing it; the pass after it put one back

This task was opened to fix `model-plan` not reading `agent_unfit`. It reads it in four places, acts on it
on every agent lane, and says so in its own output - the fix was already there, written deliberately, with
its reasoning in a docstring:

> Only the order changes: an unfit model deep in a chain is a fallback of last resort, and that is worth
> having when everything above it is rate-limited.
> — `demote_unfit`, model-plan:1602-1603

That is the same argument as the boundary the request itself set - *do not shorten the chains to achieve
purity; a shorter chain that collapses is worse than a chain with an imperfect tail* - reached
independently and already shipped. The eight `ling-3.0-flash-*` positions that prompted this were not
evidence the policy was being ignored. They are what honouring it looks like: every one of them sat in the
tail of its lane, which is precisely `demote_unfit`'s output shape.

The tier-scope question the request asked to be decided deliberately was also already decided, and already
written down where a future reader will find it - `AGENT_LANES` at model-plan:1520 covers `code`, `plan`,
`review`, `reasoning` and deliberately excludes `fast` and `bulk`, "a model that abandons a hundred-step
task is still the right one for a title or a bulk pass". `policy-drift` enforces the identical scope at
policy-drift:87. `codestral` leading the `fast` lane is that decision working, not a leak.

So the premise was wrong, and this file records that as plainly as it records the fix, because the wrong
premise is the more expensive half of the lesson: the "obvious" fix here was the harmful one.

## What was actually wrong, and what shipped

`chain_for` builds a chain, then four ordering passes run over it (model-plan:2667-2670): spread, demote,
head rule, spread. The head is genuinely protected - `one_head_per_provider`'s `leadable()` refuses an
unfit row. Mid-chain order was not. The last `spread_providers` walked the chain looking for a next link on
a different provider from the one before it, with no idea that fitness existed, and where the only
remaining candidate on a different provider was the unfit one, it took it - undoing part of the
`demote_unfit` pass that had run two lines earlier.

Measured on `review`: `demote_unfit` correctly put `ling-3.0-flash-sante:free` last, behind `gpt-5.6-luna`;
the pass immediately after moved it in front, because links 3 and 5 were both opencode-go. The live `plan`
chain carried the same fingerprint - unfit at link 3, fit `mimo-v2-omni` at link 4.

The fix gives `spread_providers` an optional `pol`: while any fit candidate remains in the pool, only fit
candidates are considered for the next position, so it still reorders freely among links of equal fitness
but cannot cross the fit/unfit boundary. Every row is emitted exactly once, so chain length cannot change -
and the live run confirms it did not. Only the last call passes `pol`; the first stays fitness-blind
because it runs before any fit/unfit order exists to preserve, and those passes book providers globally,
so disturbing them moves heads on other lanes. The comment block above the four passes already recorded
that two other orderings had been tried and both were wrong; it now also records why a fourth ordering is
not the answer, so the next person does not re-try one blind.

## Why the change originally asked for was not made

Because it was measured first, and it loses. Dropping `agent_unfit` models from the agent lanes' candidate
pool - at `chain_for()` entry, so the builder gets a fair chance to backfill - was run on a throwaway copy
of the planner against the live config:

| lane | chain length | if excluded | head | head if excluded |
|---|---|---|---|---|
| reasoning | 5 | 5 | z-ai/glm-5.3-flash (nim, 0.77) | glm-5.3 (opencode-go, **paid**, 0.42) |
| code | 6 | **5** | poolside/laguna-s-2.1:free (0.45) | z-ai/glm-5.3-flash (nim, 0.82) |
| plan | 5 | **4** | mimo-v2.5-pro (0.89, quality 90%) | poolside/laguna-s-2.1:free (**0.34, quality 18%**) |
| review | 6 | **5** | z-ai/glm-5.3-flash (nim, 0.82) | unchanged |

Three of four lanes get shorter and all four end up under the configured `chain_depth: 6`. Worse, because
the ordering passes book providers globally through `HEADS_TAKEN` and `BOOKED`, removing tail candidates
reshuffles *heads*: `plan` loses a 0.89-scoring head for a 0.34-scoring one, and `reasoning`'s head lands
on the paid opencode-go subscription that `paid_tiers` exists to keep it off. Nothing backfills the gaps,
because the builder's own rejection lines account for the whole remaining pool (tokens/min, exhausted daily
allowances, `does not answer at 30k`, `midchain_unsafe`, and a local floor that cannot call tools).

This option is closed by measurement, not deferred. It is kept here because it is the argument against the
obvious fix, and the next person to look at eight unfit models sitting in four chain tails will want it.

## The live proof

Same-moment control, `--check` immediately before and after the install (identical cached probe data, so
this isolates the change from the day's drift):

```
lane        before  after   chain after
reasoning     4       4     mimo-v2.5-pro | nemotron-3-super | laguna-s-2.1 | UNFIT:ling-sante
code          5       5     glm-5.3-flash | deepseek-v4.1-flash | nemotron-3-super | gpt-5.6-luna | UNFIT:ling-sante
plan          4       4     glm-5.3-flash | minimax-m2.7 | UNFIT:ling-sante | UNFIT:ling-vl
review        5       5     laguna-s-2.1 | nemotron-3-super | deepseek-v4.1-flash | gpt-5.6-luna | UNFIT:ling-sante
```

`review` is the only lane whose order changed, from `... deepseek-v4.1-flash | UNFIT:ling-sante |
gpt-5.6-luna` to `... deepseek-v4.1-flash | gpt-5.6-luna | UNFIT:ling-sante`. No length moved.

Then `--apply --write` for real (forcing `--verify`, so every choice was re-probed live), proxy restart ok,
and the live layout re-resolved from `router_settings.fallbacks` through `model_list`:

```
=== BEFORE ===              === AFTER ===
code        7  .....UU      code        7  .....UU
plan        6  ...U.U  <--  plan        6  ....UU
review      7  .....UU      review      7  .....UU
reasoning   8  ......UU     reasoning   8  ......UU
unfit-above-fit: 1          unfit-above-fit: 0
```

Every lane the same length; the one violation gone. In `plan`, `openai/mimo-v2-omni` moved up from link 4
to link 3 and `openrouter/inclusionai/ling-3.0-flash-sante:free` down from link 3 to link 4, leaving both
unfit entries contiguous at the tail where `demote_unfit` intended them. `/health/liveliness` 200,
`/health/readiness` 200, `litellm.service` active.
