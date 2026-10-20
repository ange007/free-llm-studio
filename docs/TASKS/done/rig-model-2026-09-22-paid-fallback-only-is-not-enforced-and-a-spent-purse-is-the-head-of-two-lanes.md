---
id: rig-model-2026-09-22-paid-fallback-only-is-not-enforced-and-a-spent-purse-is-the-head-of-two-lanes
project: free-llm
source: measurement
severity: critical
depends_on: []
evidence:
  - "`/etc/litellm/providers.yaml` says `paid_fallback_only: [code, reasoning, review]` and
    `paid: {opencode-go: true}`. `/etc/litellm/config.yaml` as written at 09:11 on 2026-09-22 puts the paid
    service at the **head** of two of those three lanes, resolved by `api_base` against
    `providers-registry.json`:
    `reasoning` -> `opencode-go` (openai/glm-5.2, https://opencode.ai/zen/go/v1) **weight 20 = 95.2%**,
    `openrouter-free` weight 1 = 4.8%;
    `review` -> `nim` weight 20, `opencode-go` weight 1 = 4.8%.
    `code` is currently clean (nim 20, openrouter-free 1) - it had just been re-planned."
  - "**The purse those lanes are spending is empty.** `/etc/litellm/usage.json`, same morning:
    `limits.purse.monthly.percent = 100.0`, against `opencode_purse.monthly = 60` and the snapshot's own
    `ceiling_percent: 85`. `rolling 0.0`, `weekly 36.0`. So `reasoning` sends 95 of every 100 calls into a
    subscription window that is fully spent."
  - "That is exactly what the lanes answer. One minimal probe per lane through the gateway's own key,
    `max_tokens: 1`, 2026-09-22 08:56 EEST: `plan` -> **HTTP 429**
    `OpenAIException - Go usage limit exceeded. Received Model Group=plan`; `reasoning` -> **timed out**;
    `review` -> **timed out**; `code` -> `400 Invalid model name`; `bulk` -> **200**; `fast` -> **200**.
    The two lanes that answer are the two with no opencode-go deployment at all."
  - "The spend log agrees for the day: `openai` (= opencode.ai) 313 calls today of which 137 failed, and
    136 `RateLimitError` rows in 24h whose message is `Go usage limit exceeded`, spread across
    `Model Group=review` (97), `=reasoning` (19) and `=code` (16)."
  - "`rig-autodispatch` knows the purse is spent and dispatches anyway. `budget_ok()` reads
    `limits.purse.*.percent`, finds `monthly 100.0 >= PURSE_MAX_PCT 95`, sets `spent_purse` - and then,
    because a free provider shows headroom, demotes it to a parenthetical:
    `(the paid purse is 100% through its monthly window (limit 95%), but free capacity carries the work)`.
    True in aggregate and false for `reasoning`, whose work is 95% paid."
  - "**A checker does exist and is firing** - `rig-health` run live at 09:13 says
    `[!] tier reasoning is led by a paid model (glm-5.2) — no free one passed today`. So this is not an
    unnoticed condition; it is a noticed one that nothing acts on. `rig-health:137` and
    `chain-audit:85` are the two readers besides `model-plan`."
  - "But both checkers ask the question the way this audit is about: `if tier in fallback_only and
    (provider in paid or provider == \"openai\")`, where `provider` is `primary.split(\"/\")[0]` - the
    **model prefix**, not the endpoint. Two consequences, both live: `fast` is `openai/codestral-latest`
    on `https://api.llm7.io/v1`, a *free* service, and would be flagged as paid if it were ever named in
    `paid_fallback_only`; and `review`'s genuinely paid opencode.ai deployment sits at weight 1 behind the
    primary, so the check - which reads only the primary - does not see it at all. `review` is in
    `paid_fallback_only`, carries a paid deployment, and passes."
acceptance: "a config in which a lane named by `paid_fallback_only` carries a paid deployment at anything
  other than the tail of its chain is refused before it is applied, and named - proven by constructing that
  config under `--dry-run` and showing the refusal. And separately: with the purse over its ceiling,
  a lane whose head is that paid service is not dispatched onto, or is re-planned off it."
generated_by: measurement
proposed_on: 2026-09-22
---

# `paid_fallback_only` is not enforced, and a spent purse is the head of two lanes

This is the mechanism behind this morning's incident, and it is a plain contradiction between two files
that nothing compares.

## The contradiction

    providers.yaml:  paid_fallback_only: [code, reasoning, review]
    providers.yaml:  paid: {opencode-go: true}

    config.yaml:     reasoning -> opencode-go  weight 20   (95.2% of the lane)
                                  openrouter-free weight 1  ( 4.8%)
                     review    -> nim          weight 20   (95.2%)
                                  opencode-go  weight 1    ( 4.8%)

"Fallback only" means the paid service should be reached after the free ones have failed. `reasoning` puts
it first, with twenty-to-one odds, under `routing_strategy: simple-shuffle`.

## Why it mattered today

The subscription window behind `opencode-go` is at **100%** of its month, against a ceiling of 85. A lane
whose head is that service does not fall back gracefully - it collects `Go usage limit exceeded`, and that
refusal carries a retry-after of 1.7 million seconds, which LiteLLM honours as a per-deployment cooldown of
19.8 days. One spent purse, one mis-weighted lane, and the deployment is retired for three weeks.

Probed live: `plan` 429, `reasoning` timeout, `review` timeout. `bulk` and `fast` answer - and they are the
only two lanes in the whole config with no `opencode.ai` deployment behind them. That is not a coincidence,
it is the finding.

## Two things missing, and they are different

1. **A check that names the service rather than the protocol, and looks past the primary.** The check
   itself is not missing - `rig-health` printed
   `[!] tier reasoning is led by a paid model (glm-5.2) — no free one passed today` while this was being
   written. It is missing in two specific ways, both of them the same mistake this audit is about:
   * it decides "is this paid" from `primary.split("/")[0] == "openai"`, the SDK prefix. On this rig
     `openai/` is `https://opencode.ai/zen/go/v1` fifteen times and `https://api.llm7.io/v1` twice - a paid
     subscription and a free account under one prefix. `basket_of_entry()` in `model-plan` already resolves
     this correctly from `api_base`; the two checkers do not use it.
   * it reads only the **primary**. `review` is in `paid_fallback_only`, carries an `opencode.ai`
     deployment at weight 1, and passes the check clean. A paid service at 5% of a lane is still not a
     fallback.
   And nothing *acts* on the warning: `rig-health` is a report a person reads. No writer refuses, and
   `policy-drift` - which already compares the policy to the config - does not carry this comparison.
2. **A consequence for a spent purse.** The purse ceiling is known (`opencode_purse.monthly: 60`,
   snapshot `ceiling_percent: 85`), the reading is known (100.0), and the only thing that happens is a
   parenthetical in a dispatch message. Crossing it should re-plan the lanes that depend on that service,
   or stop dispatching onto them - not annotate the decision to dispatch onto them anyway.

Note the order matters: fixing only (2) leaves `reasoning` weighted 95% onto a paid lane it was never meant
to lead with; fixing only (1) leaves the rig spending a purse it has already exhausted whenever the weights
happen to be legal.

## What is correct here and should be left alone

* **`model-plan` resolves a deployment's service from its `api_base`, not from its model prefix.**
  `basket_of_entry()` - *"Twenty-three providers are written `openai/<model>` with an `api_base`, so the
  prefix says `openai` for all of them and cannot identify the account"* - reads
  `providers-registry.json` and gets it right. The planner does **not** lose provider identity when it
  rewrites `config.yaml`; that was checked specifically and it is sound. Every deployment it writes carries
  the `api_base` and the `extra_headers` the endpoint needs (`serving_headers()`, keyed on host).
* **The weights themselves are expressed and carried.** `weight` reaches `config.yaml` and the router
  honours it; the fault is which way it points, not that it is lost.
* **`max_budget` / `budget_duration` on the three `*-paid` deployments** (`reasoning-paid` $0.02/1d,
  `reasoning-paid-cheap` $0.02/1d, `review-paid` $0.15/1d) - per-deployment money ceilings that do bind at
  the router. Those are the paid lanes doing the right thing.
* **`rig-health` noticing at all.** It caught `reasoning` unprompted, alongside
  `identical routes ...: code x2, plan x2, reasoning x2, review x2` and
  `the OpenRouter credit is nearly spent: $-0.20`. The report is working; what is missing is teeth and a
  service-level notion of "paid".

One cosmetic bug seen in passing, too small for its own file: `rig-health:150` prints
`OpenRouter credit: $-0.20 (price ceiling $None/1M)` because it reads `policy.get("max_input_price")` and
`providers.yaml` has no such key - one more declared-but-absent lookup, this one harmless.

---

## Done, 2026-09-22 — `rig/.paid-fallback-only-is-a-gate-not-a-report.py`

Worse at 14:20 than at 09:11: **all three** named lanes were led by `opencode-go` at weight 20-of-21. Over
the 40 `config.yaml` snapshots in `/etc/litellm/.git` the paid service leads a named lane in 28 of them.

### How it reached the head — found, not guessed

`chain_for` places paid behind free correctly, and then `smart_first` lifts it straight back:

    flat = set(pol.get("flat_rate_providers") or ())                                # {'opencode-go'}
    paid = {p for p, ok in (pol.get("paid") or {}).items() if ok and p not in flat}  # -> empty

On a lane in `smart_first_tiers` the highest-rated model takes first place and the subscription is not
counted as paid at all. Its own comment says *"The purse is bounded elsewhere (purse_capacity + the tier's
capacity floor)"* — and that bound did not exist for the model that led the lane: `purse_capacity()`
returns `None` for the subscription's **free band** (no `purse_in` price), and measured what is left
against 100% rather than against the published `ceiling_percent: 85`.

### The gate

`lane_chain` / `chain_rank` / `paid_fallback_violations` in `model-plan` read the whole chain — the
weighted head of the lane group, then `-fb1`, `-fb2`, … — and ask `basket_of_entry()` which **service**
each deployment spends, reusing the resolver this file already had rather than adding a fourth copy of
the one `model-usage-json` (7de74d8 (archive: «fix: a service is named by its endpoint, not its protocol»)) and `llm-stats` (a1917b0 (archive: «audit: a model name is not a service - six findings, one fixed»)) each grew today. `paid_to_the_tail` repairs
first and the writer refuses what survives, beside the lane-never-empty guard, leaving the live config
untouched. `--dry-run CONFIG` asks the same question of a file.

    $ model-plan --dry-run /etc/litellm/config.yaml
    [!!] REFUSED: 6 paid deployment(s) stand ahead of a free one on a lane the policy says paid may
         only fall back onto:
         code: openai/glm-5.3 (opencode-go) at step 1, while
               openrouter/inclusionai/ling-3.0-flash-sante:free is still free at step 6
         reasoning: openai/glm-5.3 (opencode-go) at step 1, …
         review: openai/glm-5.3 (opencode-go) at step 1, …
    exit=1

    $ model-plan --dry-run <the same file with paid moved to the tail>
    ok: every lane `paid_fallback_only` names keeps its paid deployments at the tail of its chain.
    exit=0

    $ model-plan --dry-run <paid put back at step 2 of `review` alone>
    [!!] REFUSED: 1 … review: openai/glm-5.3 (opencode-go) at step 2, while
         nvidia_nim/deepseek-ai/deepseek-v4.1-flash is still free at step 5
    exit=1

    $ model-plan --dry-run <a paid head on `plan`, a lane the policy does not name>
    ok … exit=0

Named `fast` in `paid_fallback_only` on a policy copy: `openai/codestral-latest` on
`https://api.llm7.io/v1` is **not** flagged. A check on `primary.split("/")[0]` would flag it. The local
model is ranked behind paid, because *"the local model is the floor, always last"* is this file's own
opening rule; a lane with **no** free deployment at all is not an offence, because refusing it would leave
the lane un-replanned rather than free.

### The purse

`purse_windows()` reads `usage.json`'s `limits.rows` — the published row carrying the percentage *and* the
ceiling and naming the account (`lane: opencode-go`), the same row `rig-autodispatch`'s `budget_ok()`
reads. `spent_purses()` turns it into a verdict, `purse_capacity()` now measures against the ceiling, and a
basket over it plans at zero capacity for **every** model of the subscription, free band included.

    spent_purses() at monthly 80.0% / 84.9%          -> not spent
                           85.0% / 90.0% / 100.0%    -> {'opencode-go': 'monthly … of a 85% ceiling'}

    $ model-plan --check --tier reasoning
      opencode-go has spent its purse (monthly 100.0% of a 85% ceiling) — its models plan at zero
      capacity and do not lead a lane

`model-plan --apply --no-verify` (live config untouched, md5 identical before and after) then produced a
proposal whose three named lanes are led by `nvidia_nim` / `openrouter` free models with both paid
deployments at the tail, and that proposal passes `--dry-run` clean.

### Left alone

`basket_of_entry()`, the weights themselves, and `max_budget` / `budget_duration` on the `*-paid`
deployments — all three checked and correct, as this file said. `rig-health:137` and `chain-audit:85` still
ask the prefix question; they are another agent's, and `--dry-run` is now the answer they can call.

---

## Done, 2026-09-22 (second pass) — `rig/.rig-health-chain-audit-ask-the-endpoint-not-the-primary.py`

The remaining half of this file: `rig-health:137` and `chain-audit:85` still decided "paid" from
`primary.split("/")[0] == "openai"`. Both now call `model-plan --dry-run CONFIG` once per run and fold its
answer into the report they already print, rather than growing a fourth and fifth copy of
`basket_of_entry()`/`lane_chain()` in two files that otherwise never touch YAML deployment structure. Model
prefix on this rig is not the deployment's service — see `basket_of_entry()`'s own docstring, quoted above —
so identity now comes from `api_base` resolved against `providers-registry.json`, and the whole chain is
read (weighted head, then `-fb1`, `-fb2`, …), not only the primary.

Both hosts named in the brief were checked rather than assumed: `rig-health` and `chain-audit` exist only on
the gateway (`192.168.1.162`, hostname `openwebui`), installed at `/usr/local/bin/`; `192.168.1.232`
(`devtools`) has neither. `rig-health.timer` fires both daily at 06:10 — `rig-health.service` runs
`rig-health` then, as a `-`-prefixed `ExecStart` (a nonzero exit is a report, not a unit failure),
`chain-audit`.

### Proven with real fixtures on the gateway, old vs. new, side by side

`fast` named in `paid_fallback_only`, primary `openai/codestral-latest` on `https://api.llm7.io/v1` (free):

    OLD rig-health / chain-audit:  "tier fast is led by a paid model (codestral-latest)"      — false positive
    NEW rig-health / chain-audit:  not flagged; model-plan --dry-run: "ok ... exit 0"

`review`: free primary → `openai/glm-5.2` on `https://opencode.ai/zen/go/v1` at step 2 → free
`openai/codestral-latest` on llm7 at step 3 (paid behind the primary, ahead of a later free step):

    OLD rig-health / chain-audit:  no mention of review at all                                — false negative
    NEW rig-health / chain-audit:  "review: openai/glm-5.2 (opencode-go) at step 2, while
                                     openai/codestral-latest is still free at step 3"

The real live config, run through the installed tools after the patch (`code`/`reasoning` carry
`opencode-go` correctly at the *tail*, `review` is a single free deployment — a genuinely clean set of
`paid_fallback_only` lanes):

    $ model-plan --dry-run /etc/litellm/config.yaml
    ok: every lane `paid_fallback_only` names keeps its paid deployments at the tail of its chain.
    $ /usr/local/bin/rig-health   # RC=0, unchanged findings: duplicate routes, two unmeasured
                                   # primaries, a spent OpenRouter credit — no paid_fallback_only line
    $ /usr/local/bin/chain-audit  # RC=1, same three pre-existing findings, no paid_fallback_only line
    $ systemctl start rig-health.service && systemctl is-failed rig-health.service
    inactive   # the `-` on chain-audit's ExecStart still absorbs its report-only exit code

No new blanket warnings were introduced: the only lines that changed between the old and new tools on the
live config are the ones this fix targets, and none appeared where none belonged before.

### Left alone

Everything else in both files — duplicate-route detection, the catalogue-size check, tool-call measurement
matching, the OpenRouter balance read, the denied/duplicate/local-model-last chain rules in `chain-audit` —
is untouched. Those checks compare model strings or litellm provider prefixes that are not ambiguous the way
`openai/` is (`ollama/` genuinely always means the local model), so they were not part of this defect.
