---
id: rig-model-2026-09-22-the-spend-log-has-four-answers-for-who-served-this-call
project: free-llm-studio
source: measurement
severity: major
depends_on: []
evidence:
  - "**Four different fallbacks for an empty `model_group`, in tools that all claim to report the same
    thing.** `model-usage-json:35,125` and `llm-stats:7` and `model-guard:583` and `model-repair:265` use
    `coalesce(nullif(model_group,''), model)` - the row is filed under the *model string*;
    `model-reliability:36` and `model-usage:18,34,41,51` use `coalesce(nullif(model_group,''),'?')`;
    `model-reliability:56` uses `'unknown'`; `model-health:242` uses `coalesce(model_group,'')`.
    Measured: **531 rows in 24h have an empty `model_group`**, so those rows land in four different buckets
    depending on which tool is asked."
  - "The `model`-string fallback is not neutral. In 24h there are ~16 shapes and ~134 rows where the
    `model` column holds the *alias name itself* - `review`, `plan`, `code`, `bulk`, `fast` - because the
    call never routed. `coalesce(nullif(model_group,''), model)` files those under the lane, so a lane
    appears to have served itself, and its failure count rises for calls it never made."
  - "**Two identity columns that contradict each other.** 24h: `model_group=reasoning, model=openai/glm-5.3,
    custom_llm_provider=gemini` (19 rows) and `model_group=reasoning, model=gemini/gemini-3.6-flash,
    custom_llm_provider=openai` (16 rows). The model prefix and the provider column disagree on the same
    row, so neither field alone can be trusted as the service."
  - "**`llm-stats` and `model-reliability` still group on bare `custom_llm_provider`,** which said `openai`
    for both `https://opencode.ai/zen/go/v1` (313 calls today, the paid subscription) and
    `https://api.llm7.io/v1` (2 calls, a free 1200/day account). `model-usage-json` was corrected for this
    today (`7de74d8` (archive: «fix: a service is named by its endpoint, not its protocol»)) and `llm-stats` has been corrected by this audit
    (`rig/.llm-stats-agrees-with-the-policy.py`). **`model-reliability` has not**, and unlike the other two
    its output is consumed: `reliability.json` feeds `model-plan`, so a paid subscription's reliability and
    a free endpoint's are being averaged into one figure that changes routing."
  - "**`unknown` is written into the allowance table as though it were a service.** Today's snapshot:
    `unknown 400 calls, 400 failed, day_capacity null, percent null`. Measured, those rows are 100%
    failures with **all four** of `model`/`model_group`/`custom_llm_provider`/`api_base` empty - 477 in 24h
    (15.0% of all rows), 809 in 7d - and their `error_class` is `HTTPException` 268 and `Exception` 209,
    with messages `401: LiteLLM Virtual Key expected. Received=gAAA...` (270) and `No api key passed in.`
    (211). They never reached a provider at all. They are a client-authentication fault wearing a
    provider's clothes."
  - "The emptiness is structured, which makes it fixable rather than mysterious. Only four patterns of
    (model, model_group, provider, api_base) ever occur in 24h: all four present (2557 rows, 752 failed),
    all four empty (477, all failed), provider+api_base empty (91, all failed), model_group+provider+
    api_base empty (54, all failed). `api_base` is empty **iff** `custom_llm_provider` is empty - 0 rows
    with one and not the other. So every row that reached a provider can be attributed by endpoint, and
    every row that cannot be attributed did not reach one."
  - "`custom_llm_provider` has taken exactly **eight** values in the table's entire history (85,289 rows
    since 2026-08-03) plus the empty string: `nvidia_nim, openrouter, openai, gemini, mistral, groq,
    ollama_chat, ollama`. It is never NULL - the absent case is always `''`, so any mapping keyed on
    `IS NULL` misses all 6,284 such rows."
acceptance: "one derivation of \"which service served this call\", used by every tool that reads the spend
  log, that resolves the endpoint before the protocol and says `unrouted` rather than naming a lane when the
  call never left the proxy - proven by running two of the tools over the same window and showing they agree
  row for row, including on the 477 unattributable rows."
generated_by: measurement
proposed_on: 2026-09-22
priority: P1
estimate_h: 3
triage: "llm-stats, model-usage-json (provider_map, b525c8bc (archive: «provider_map: one reader of the registry for the gates, the planner…»)) and reliability.json now name the endpoint or prefix; 6 sites still coalesce model_group to model (model-usage-json:47,137, model-repair:284, model-guard:670); no unrouted, no shared helper (2026-10-18)"
---

# The spend log has four answers for "who served this call"

Not one of the tools is wrong on its own terms. They just do not agree, and the disagreements land exactly
on the rows that matter - the failures.

## The four answers

For a row whose `model_group` is empty - 531 of 3,181 rows in 24 hours - the rig currently says:

| tool | what it calls that row |
|---|---|
| `model-usage-json`, `llm-stats`, `model-guard`, `model-repair` | the contents of `model` |
| `model-reliability` (tier query), `model-usage` | `?` |
| `model-reliability` (group query) | `unknown` |
| `model-health` | `''` |

The first one is the dangerous one, because `model` on an unrouted row is often the *lane name* - the
caller asked for `review` and nothing behind `review` was reached, so the row reads `model = review`. The
alias then appears in the usage table having served itself, with a failure for every attempt. About 134
rows in 24h look like this.

## Two columns that disagree on the same row

35 rows in 24 hours have a `model` prefix and a `custom_llm_provider` that name different providers:

    model_group=reasoning  model=openai/glm-5.3            custom_llm_provider=gemini   19 rows
    model_group=reasoning  model=gemini/gemini-3.6-flash   custom_llm_provider=openai   16 rows

Which is it? Neither field can answer alone. The field that *can* is `api_base` - and the structural
measurement above says it is present on every row that reached a provider, with no exceptions.

## The one already half-fixed, and the one that still matters

`custom_llm_provider = openai` covered two unrelated accounts. `model-usage-json` was corrected today
(`7de74d8` (archive: «fix: a service is named by its endpoint, not its protocol»), "a service is named by its endpoint, not its protocol") and `llm-stats` by this audit. That
leaves **`model-reliability`**, and it is the one whose output is actually consumed - `reliability.json`
is read by `model-plan`. A paid subscription that answers reliably and a free endpoint that does not are
currently one number.

There is also a maintenance shape worth choosing deliberately: the fix in `model-usage-json` is a
hand-written nine-entry `AS_POLICY_BY_HOST` map, while `/etc/litellm/providers-registry.json` already
carries `api_base -> allowance` for **43 of its 49 providers** and `model-plan.basket_of_entry()` already
reads it for this exact purpose. Two tables that must be kept in step, where one would do. The current
fallback is honest (an unmapped endpoint keeps its SDK name rather than being folded into someone else's
account), so this is a maintenance question rather than a correctness one - but the moment a tenth
`openai/`-protocol provider is enabled, its calls file under `opencode-go` until someone remembers.

## `unknown` is not a service

400 calls today, every one a failure, `day_capacity: null`, sitting in the allowance table between `google`
and `opencode-go` as though it were a provider we buy from. They are 401s and missing keys - requests that
never left the proxy. They belong in the failure report (where they already are) and not in a table whose
purpose is "how much of each service's day is left". Their presence there is why "the spend log has rows
that cannot be attributed to a service" reads as a logging defect when it is really a client defect.

## What is correct here and should be left alone

* **`api_base` is logged on every routed row.** Measured with no exceptions in 24h. The identity the rig
  needs is already in the record; the tools just were not reading it.
* **`model-health:213`** already carries the right comment and the right query - *"`custom_llm_provider`
  says `openai` for every OpenAI-compatible provider - so no single field is [enough]"* - and groups on
  `api_base`, `custom_llm_provider` and `model` together. That is the model the other tools should follow.
* **`model-usage-json`'s failure block** (`FAILURES_SQL`) - the redaction of `gAAA…`/`sk-…`/hex runs and
  the newline/pipe `translate` are both load-bearing, documented, and demonstrably working: Gemini's
  multi-line 429 body and 125 distinct masked key forms both survive into readable grouped rows.
* **`room_share`** - `metadata->>'user_api_key_alias'` is the only room-level handle in this log and the
  four-bucket split is essentially complete: only 6 rows in 7 days are named and match none of the three
  prefixes.
* One dead detail worth a line rather than a task: the `litellm-internal-health-check` bucket has matched
  **nothing since 2026-09-09** (22,013 rows all time, last one twelve days ago), which is consistent with
  `general_settings.background_health_checks: False`. The exclusion is harmless, not broken.

## Audit 2026-10-26 (REAL)

Still open (2026-10-18 read; the six model_group-to-model coalesce sites model-usage-json:47,137, model-repair:284, model-guard:670 remain): no single derivation of "which service served this call", no `unrouted`.
