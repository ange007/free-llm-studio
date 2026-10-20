---
id: rig-model-2026-09-15-seven-tables-agree-on-nothing-about-a-prefix
project: free-llm
source: measurement
severity: minor
evidence:
  - "Filed while closing rig-model-2026-09-15-four-derived-facts-that-still-have-two-answers, whose other
    three items (provider-audit's paid set, the two amber thresholds, the `unknown` bucket rendering as a
    paid lane) are fixed. This one is not - read in full, it is the shape of change that task's own text
    already called out: 'a gateway-wide change and wants its own pass'."
  - "Read directly, not from the filing's summary: `devtools-stacks/litellm/model-usage-json:287-293`
    (`AS_POLICY`) maps `openrouter -> openrouter-free` and `openai -> opencode-go`.
    `devtools-stacks/litellm/provider-state:136-137` (`BUCKET`) maps `openrouter -> openrouter-free` too,
    but refuses `openai` outright - its own comment: '`openai/` is not a provider of ours: it is the shape
    twenty-three of them speak, so it can only be resolved by the api_base above. Guessing here is what
    produced the `openai` bucket.' `devtools-stacks/litellm/tool_probe.py:261-264` (`PREFIX_TO_PROVIDER`)
    and `devtools-stacks/litellm/model-context-bench:177-180` (the identical dict, copied) both map
    `openrouter -> openrouter` (no `-free`) and `openai -> opencode-go`. `devtools-stacks/litellm/model-plan`
    holds a fifth and sixth: `PROVIDER_ALIAS` (line 308, basket -> prefix, the opposite direction from every
    other table here) is read forward at lines 384/1017 and inverted back to basket at lines 817-818,
    1042-1043 and 2231-2232 - three separate inversions of the same dict rather than one reverse table."
  - "The `openrouter` disagreement may not be a bug: `providers.yaml`'s `capacity:` block carries both
    `openrouter-free: 1000` and `openrouter: 1000` as distinct keys, and `paid:` carries `openrouter: false`
    - i.e. the policy already tracks the free band and the paid balance as two baskets sharing one SDK
    prefix. Which one a given `openrouter/...` call belongs to depends on the model/key, not the prefix
    alone, so collapsing the four tables' prefix maps to agree without that extra context risks making one
    of them wrong instead of both."
  - "The `openai` disagreement looks more like a real bug: `provider-state`'s comment describes fixing
    exactly this guess before ('Guessing here is what produced the `openai` bucket'), and
    `model-usage-json`'s own comment describes the same underlying ambiguity ('LiteLLM names a provider by
    its SDK ... the policy names it by the service we buy from') but resolves it by guessing anyway. Only
    `provider-state` has the extra data (the registry's `api_base`, cross-referenced against
    `config.yaml`) needed to resolve `openai/` correctly instead of guessing; `model-usage-json`,
    `tool_probe.py` and `model-context-bench` do not have that cross-reference available where their maps
    are read, so removing the guess there would misattribute today's opencode-go traffic to `unknown`
    rather than fix anything - the same failure mode rig-model-2026-09-15-four-derived-facts-that-still-
    have-two-answers's fourth item was just closed for."
acceptance: "One canonical prefix -> basket table, read from the registry (which already carries `prefix`
  per provider, per `provider-state`'s own comment) by every one of the six readers named above, so
  `openrouter/openrouter-free` and `openai` have exactly one answer each instead of three. Where a reader
  needs the free/paid split, distinguish by request-level data, not the SDK prefix. `PROVIDER_ALIAS` in
  `model-plan` is either that table's reverse direction or is retired in favour of it, not a seventh copy."
generated_by: measurement
proposed_on: 2026-09-15
---

# One SDK prefix, six tables, no agreed answer

Every one of the readers above was written to solve its own instance of the same problem - LiteLLM names a
provider by the SDK it speaks (`nvidia_nim`, `gemini`, `openai`, `openrouter`), the policy and the catalogue
name it by the service the rig buys from (`nim`, `google`, `opencode-go`, `openrouter-free`) - and each
wrote its own dict rather than reading a shared one. Four of them (`model-usage-json`, `provider-state`,
`tool_probe.py`, `model-context-bench`) hold near-duplicate `PREFIX_TO_PROVIDER`-shaped maps that disagree
on two names; a fifth (`model-plan`) holds the same relationship inverted and un-inverts it three separate
times rather than keeping the reverse table too.

Not fixed in this pass, for the reason the filing that surfaced it already gave: unifying these needs to
decide, for `openrouter`, whether the free band and the paid balance can be told apart from a prefix at all
(the policy already tracks them as two baskets under one SDK name), and for `openai`, whether every reader
can be given the registry cross-reference `provider-state` uses to resolve it correctly rather than guess -
which is a data-plumbing change to four files' call sites, not a one-line dictionary edit. That is real work
and deserves its own measured pass rather than a rushed unification inside a task that was scoped to four
smaller, independent items.

## Closed 2026-10-13 (triage): done

Evidence: provider_map.py (b525c8bc (archive: «provider_map: one reader of the registry for the gates, the planner…»)); PROVIDER_ALIAS gone; twin done/rig-model-2026-10-04-provider-map-s02-delete-the-other-copies.md
