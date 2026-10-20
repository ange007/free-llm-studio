---
id: rig-model-2026-09-22-each-service-has-its-own-limit-shape-and-the-policy-has-one
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "Eight services are actually served by `/etc/litellm/config.yaml` (resolved by `api_base` against
    `providers-registry.json`, not by model prefix): `google`, `groq`, `llm7`, `mistral`, `nim`, `ollama`,
    `opencode-go`, `openrouter-free`. The policy's `enabled:` list names two more that no deployment
    serves - `cohere` and `github_copilot` - and `capacity:` carries three rows nothing can spend:
    `cerebras`, `github_copilot`, `openrouter`."
  - "`ollama`'s `capacity: 1000000` is a placeholder, not a limit: a local endpoint's scarce resource is
    concurrency and VRAM, not requests a day. That placeholder is load-bearing in the wrong place - it pins
    `rig-autodispatch.budget_ok()`'s headroom maximum at 1.0 and makes its refusal branch unreachable (see
    `rig-autodispatch-2026-09-22-the-budget-gate-cannot-refuse-and-never-learns-which-lane`)."
  - "`opencode-go` - the busiest service on the rig, 313 of today's calls - has **no `capacity:` row at
    all**, so its allowance line reads `day_capacity: null, percent: null`. Its real limit is a percentage
    of a subscription window, modelled entirely separately in `opencode_purse: {free_daily: 500,
    rolling: 12, weekly: 30, monthly: 60}` and read from `opencode-usage.json` into `limits.rows`.
    Two limit systems, one file, and the dispatcher reads only the first."
  - "`cohere` is in `enabled:` and `free_providers:`, carries `provider_request_cap: 100` and
    `provider_rpm: 20`, and has **no `capacity:` row**. `budget_ok()` skips any row with a falsy
    `day_capacity` (`rig-autodispatch:457`), so cohere is invisible to the gate - and `allowances()` writes
    it as `day_capacity: null, percent: 0.0`, which reads as \"nothing used\" rather than \"not known\"."
  - "`github_copilot: 6` in `capacity:` and `3` in `provider_rpm:` are both stamped
    `# rig/.github-copilot-quota-is-monthly-not-daily.py, 2026-09-16` - a monthly premium-request quota
    deliberately flattened into a daily proxy. Honest and documented, but it means the rig has exactly one
    window shape (a day) and converts everything into it."
  - "Refusal shapes, measured on this gateway over 24h - they are genuinely different and only one of them
    is currently parsed for anything: `gemini` -> `RateLimitError`, upstream JSON `\"code\": 429, \"message\":
    \"You exceeded your current quota\"`, carrying `retryDelay` (39 values, max **59 s**), 606 rows;
    `openai`/opencode.ai -> `RateLimitError`, `OpenAIException - Go usage limit exceeded` plus the whole
    fallback list, retry values up to **1714459 s**, 136 rows; `groq` -> `BadRequestError`, a *capability*
    refusal not a quota one (`The model whisper-large-v3-turbo does not support chat completions`, 8 rows);
    `nvidia_nim` -> only `RouterRateLimitErrorBasic` (3 rows), i.e. our own pre-call ceiling, never its own
    429 in this window; `openrouter`, `mistral`, `ollama` -> **zero failures in 24h**."
  - "The rate dimensions the policy does declare reach the router only as per-deployment `rpm`/`tpm` in
    `config.yaml`, written by `model-plan`. Measured: 54 of 79 deployments carry `rpm`, 17 carry `tpm`,
    and the lanes that actually fail carry the least - `plan` has `rpm: None` on both deployments,
    `reasoning`'s opencode deployment has none. `provider_request_cap` and `provider_token_cap` are read by
    `model-plan` (sizing) and `model-daily-cap` (`provider_token_cap` only); no runtime path enforces
    either."
acceptance: "for every service a deployment can reach, the snapshot states the window its limit is actually
  measured in (requests/day, requests/minute, tokens/minute, a subscription percentage, or concurrency) and
  says `unknown` where the rig has no source - with no service silently reading 0% because its capacity row
  was never written. Proven by a snapshot in which `cohere`, `opencode-go` and `ollama` each read something
  a person cannot mistake for `plenty left`."
generated_by: measurement
proposed_on: 2026-09-22
---

# Each service has its own limit shape, and the policy has one

The rig converts every provider's limit into "requests per day" and then reasons about that. For Google it
is roughly right. For the other seven it is a conversion, and three of them have no such limit at all.

## What each service is actually limited by, and what the rig models

Everything in the "rig models" and "refusal seen here" columns is measured on this gateway. The
"real dimension" column is what the provider's own limit is shaped like; the ones marked **(verify)** are
asserted from how the account behaves here and should be checked against the provider's documentation
before anything is built on them.

| service | real limit dimension | what the policy models | refusal seen here (24h) |
|---|---|---|---|
| `google` (gemini) | RPM + requests/day + TPM, **per model** | the best modelled: `capacity 14400`, `model_capacity` per model (20 / 1000 / 14400), `provider_rpm 15`, `model_rpm 10`, `provider_tpm 250000`, `model_tpm` per model | 606 × `RateLimitError`, upstream `429 You exceeded your current quota`, `retryDelay` ≤ 59 s |
| `opencode-go` | a **percentage of a subscription window** - rolling / weekly / monthly | not in `capacity:` at all; modelled separately in `opencode_purse` and read from `opencode-usage.json` | 136 × `Go usage limit exceeded`, retry-after up to 1,714,459 s (19.8 d) |
| `nim` | RPM **(verify)**; `capacity: 57600` is 40 × 60 × 24, a derived day figure rather than a published one | `capacity 57600`, `provider_rpm 40` | 3 × `RouterRateLimitErrorBasic` - **our own** ceiling; its 429 did not fire in this window |
| `openrouter-free` | requests/day account-wide **and** per-model free limits, plus RPM | `capacity 1000`, `provider_rpm 20`; and `openrouter-watch` reads the real free band from the API into `limits.band` - the only service whose limit is *observed* rather than declared | 0 failures in 24h |
| `groq` | RPM + requests/day + TPM + tokens/day, per model **(verify)** | `capacity 1000`, `provider_rpm 30`, `provider_tpm 6000`, `provider_request_cap 13000` | 8 × `BadRequestError` - a **capability** refusal (`whisper-large-v3-turbo does not support chat completions`), not a quota one |
| `mistral` | RPS/RPM plus a monthly token quota **(verify)** | `capacity 2000`, `provider_rpm 30`, `provider_tpm 500000`; the monthly token window is **not modelled** | 0 failures in 24h |
| `llm7` | free account, published caps unknown here | `capacity 1200`, `provider_rpm 40`, `provider_request_cap 30000`, `provider_token_cap 1000000` - four declared limits against 2 calls today, so none of them has ever been tested | 0 failures |
| `ollama` | **concurrency and VRAM**, not a rate at all | `capacity 1000000` - a placeholder standing in for "unlimited" | 0 failures |
| `cohere` | trial keys are a **monthly call count** plus RPM **(verify)** | `provider_request_cap 100`, `provider_rpm 20`, **no `capacity:` row**, no deployment | never called |
| `github_copilot` | a **monthly** premium-request quota | `capacity 6` + `provider_rpm 3`, explicitly a daily proxy for a monthly window, no deployment | never called |
| `cerebras` | RPM + TPM + requests/day **(verify)** | `capacity 14400`, `provider_rpm 30`, `provider_tpm 60000` - and removed from `enabled:` on 2026-09-16, no deployment | never called |

## The three shapes the rig cannot express

1. **A window longer than a day.** `opencode-go`, `github_copilot`, `mistral`'s token quota and `cohere`'s
   trial count are all monthly. The only one with real machinery is `opencode-go`, and that machinery
   (`opencode_purse` + `limits.rows`) is a second, parallel limit system that the dispatcher does not read.
   `github_copilot` was converted to a daily 6 by hand.
2. **Concurrency.** `ollama` has no rate limit and a hard concurrency limit. Expressed as `capacity:
   1000000`, which is not merely imprecise - it is the value that disables the budget gate.
3. **"No source."** There is a convention for this and it is only used in one place: `limits.rows` writes
   `{"kind": "no reader", "known": false}` for paid lanes nobody can read. `allowances[]` has no equivalent
   - a provider with no `capacity:` row gets `day_capacity: null` and, if it made no calls, `percent: 0.0`.
   Zero and unknown print the same.

## What is correct here and should be left alone

* **`model_capacity:` exists and is per model.** Google's real ceiling is per model, and the policy already
  says so - `gemini-3.5-flash 20`, `gemini-3.6-flash 20`, `gemma 14400`. Six tools read it
  (`model-daily-cap`, `model-guard`, `model-plan`, `model-repair`, `chain-audit`, `model-advise`); only the
  snapshot did not, which is the defect already filed separately. The table itself is right.
* **`openrouter-watch` observing the free band instead of declaring it.** That is the shape every other
  provider's limit should have where an endpoint exists to ask.
* **`provider_tpm` / `model_tpm` existing at all.** Tokens per minute is a dimension most of this rig
  ignores, and it is at least written down and carried into `config.yaml` as per-deployment `tpm`.
* **The `# rig/.github-copilot-quota-is-monthly-not-daily.py` stamp on both derived numbers.** A converted
  number that says where it came from is the right way to carry an approximation.

## Closed 2026-10-13 (triage): obsolete

Reason: quota-watch + quota_state.py carry per-provider windows (`kind`,`unit` from registry adapter.quota), 6640a5f3 (archive: «feat: one quota state, one lane-membership setting, a /providers card…»)
