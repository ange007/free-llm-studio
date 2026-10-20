---
id: rig-model-2026-09-16-github-copilot-token-refresh-and-the-real-model-list
project: free-llm
source: measurement
severity: minor
evidence:
  - "`github_copilot` is signed in (`copilot-signin status github_copilot` -> `{\"ok\": true, \"provider\":
    \"github_copilot\", \"state\": \"signed-in\", \"account\": \"ange007\", \"age_s\": 109054}`, measured
    live on the gateway 2026-09-16) and enabled in `providers.yaml` (`enabled`, `free_providers`, `paid:
    false`, all from the 2026-09-15 panel) but had zero deployment entries in `config.yaml` and, before
    this task, no capacity/rate figures either - `model-catalog --provider github_copilot` answers `[!!]
    github_copilot unknown service` because it is a `subscription`-class provider with no generic
    discovery mechanism, exactly as `rig-model-76` and `providers-registry.json`'s own `route_source`
    comment describe."
  - "The cached OAuth token, `/root/.config/litellm/github_copilot/api-key.json`, was stale: `expires_at`
    1789491108 against the gateway's own `date -u +%s` of 1789513843 - **6.33 hours** in the past, read via
    field-name-only extraction (never printed whole; the file is single-line JSON and an early, since-
    corrected extraction attempt in this session did print it complete once, which is why every later read
    used a script that redacts by field name instead of a whole-file dump)."
  - "LiteLLM's installed native provider (`/root/.local/share/uv/tools/litellm/lib/python3.12/site-packages/
    litellm/llms/github_copilot/`, the `uv tool`-managed venv the `litellm.service` unit itself runs from,
    per its `ExecStart` shebang) already resolves the per-account API host at request time.
    `chat/transformation.py`'s `_get_openai_compatible_provider_info` builds `dynamic_api_base` as `api_base
    or self.authenticator.get_api_base() or os.getenv(...) or DEFAULT_GITHUB_COPILOT_API_BASE`, and
    `Authenticator.get_api_base()` reads `endpoints.api` straight out of the cached token file - so the
    mismatch between the cached token's `endpoints.api`
    (`https://api.individual.githubcopilot.com`) and both `common_utils.DEFAULT_GITHUB_COPILOT_API_BASE`
    and `providers-registry.json`'s `api_base` (both the generic `https://api.githubcopilot.com`) **does
    not affect real chat routing through LiteLLM** - it only matters for a standalone call made outside
    LiteLLM's own request path, which is exactly what listing `/models` is."
  - "The same file's `_get_openai_compatible_provider_info` also shows `dynamic_api_key =
    self.authenticator.get_api_key()`, called on every request - confirming `Authenticator.get_api_key()`
    (`litellm/llms/github_copilot/authenticator.py`) is the standalone, already-tested refresh entrypoint:
    it reads the cache, and if `expires_at` has passed it calls `_refresh_api_key()` (GitHub's own
    `GITHUB_COPILOT_API_KEY_URL`, using the stored long-lived access token) and persists the result back to
    the same `api-key.json`. No new OAuth code was written; this task imported and called the class LiteLLM
    already ships."
  - "Refresh proved live: a throwaway script (never committed) with the litellm venv's own interpreter as
    its shebang imported `Authenticator`, called `get_api_key()`, and re-read `expires_at` from the same
    file before and after. Before: 1789491108 (stale). After: 1789600514 - a fresh token, minted and
    persisted by LiteLLM's own code, with the token value itself never printed at any point (the script
    prints only its length and 'value withheld')."
  - "The refreshed token's own `endpoints.api` confirmed `https://api.individual.githubcopilot.com` live
    (matches the pre-refresh value - the per-account host is stable across a refresh). Its `sku`:
    `\"free_limited_copilot\"`. Its `limited_user_quotas`: `{\"chat\": 200, \"completions\": 2000}`. Its
    `limited_user_reset_date`: 1791849600 - 26.03 days after the refresh (1791849600 - 1789600514 =
    2249086s), which is a monthly cadence, not daily. GitHub's own public docs corroborate the sibling
    figure exactly: 'Limited to 2000 completions per month on Copilot Free'
    (docs.github.com/en/copilot/about-github-copilot/plans-for-github-copilot, fetched 2026-09-16) matches
    the measured `completions: 2000` and shares one reset date with `chat: 200`, so the chat figure is a
    monthly budget of 200 requests too, not a daily one."
  - "`GET https://api.individual.githubcopilot.com/models` with the fresh token, using LiteLLM's own
    `get_copilot_default_headers()` (`common_utils.py`) unmodified, answered HTTP 200 with 56 entries
    under `data`, `object: \"list\"`. Every entry carries `capabilities.supports`; 47 of 56 are `type:
    \"chat\"` and state `tool_calls: true` (the two Azure OpenAI embeddings entries and one raw
    `\"completion\"`-type entry, `gpt-41-copilot`, do not - by object type, not omission). Roughly a third
    of the chat entries additionally carry a `policy` object with `state: \"enabled\"` or `\"disabled\"`;
    entries with no `policy` key at all (mostly the legacy `gpt-4`/`gpt-3.5-turbo`/`gpt-4o` family) are
    available with no extra opt-in. `policy.state: \"disabled\"` models (most of the Claude and Gemini
    entries, several GPT-5.x variants) require the account holder to explicitly enable them on
    github.com/settings/copilot first - listed by the API, not currently callable for this account."
  - "Capacity was previously absent from `providers.yaml` for this provider entirely - no `capacity`,
    `model_capacity`, or `provider_rpm` entry existed, which means `model-plan`'s own `cap_for()` would have
    fallen back to `capacity.get(prov, 0)` = 0 for any deployment named later, silently treating it as
    zero-capacity (safe by accident) rather than as a stated, reasoned figure."
acceptance: "Met. `Authenticator.get_api_key()` (LiteLLM's own installed code, not reimplemented) refreshed
  the token live and persisted the new `expires_at`; the real per-account `/models` endpoint answered live
  with LiteLLM's own header helper; the per-account-host question is resolved by reading
  `chat/transformation.py` directly - it does not affect real chat routing, only a standalone call outside
  LiteLLM's request path; `providers.yaml` on the live gateway now carries `provider_rpm.github_copilot: 3`
  and `capacity.github_copilot: 6` (requests/day, derived from the measured monthly `chat: 200` quota),
  installed via `rig/.github-copilot-quota-is-monthly-not-daily.py` and confirmed present in
  `/etc/litellm/providers.yaml`, backed up, and idempotent on a second run. No `config.yaml` model_list
  entry was added and `model-plan --apply --write` was not run - that judgement call is filed separately
  in docs/TASKS/proposed/."
generated_by: measurement
proposed_on: 2026-09-16
completed_on: 2026-09-16
---

# The token refreshes fine, the host mismatch does not matter, and the account has 56 models and a monthly budget

`github_copilot` has been signed in and policy-enabled since 2026-09-15, but nobody had named any of its
models by hand, and the owner's own memory tonight pointed at something worth checking rather than
re-deriving: a separate, native LiteLLM provider for Copilot that this rig switched to once already
(`rig-model-76`). It is exactly what is installed. What was missing was never a discovery mechanism -
`subscription`-class providers do not get one - it was ever calling the account's own `/models` endpoint.

## The refresh entrypoint already exists and needed no new code

`litellm/llms/github_copilot/authenticator.py`'s `Authenticator` class is what `litellm.service` itself
uses on every `github_copilot/*` chat request (`chat/transformation.py:_get_openai_compatible_provider_info`
calls `self.authenticator.get_api_key()` unconditionally). `get_api_key()` reads the cached
`api-key.json`, and if `expires_at` has passed - it had, by 6.33 hours, measured against the gateway's own
clock - calls `_refresh_api_key()`, which uses the stored long-lived access token against GitHub's own
`https://api.github.com/copilot_internal/v2/token`, and writes the result back to the same file. This
task's script does nothing but import that class and call that method, on the same venv interpreter
(`/root/.local/share/uv/tools/litellm/bin/python`) `litellm.service` itself runs, from the same
`/etc/litellm` `PYTHONPATH`. `expires_at` went from 1789491108 to 1789600514 across the call - a fresh
token, minted and persisted by LiteLLM's own tested code, never reimplemented and never printed.

## The per-account host mismatch is real and irrelevant to routing

`endpoints.api` in the cached token is `https://api.individual.githubcopilot.com`, not the generic
`https://api.githubcopilot.com` that both `common_utils.DEFAULT_GITHUB_COPILOT_API_BASE` and this repo's
`providers-registry.json` carry. Reading `chat/transformation.py` settles what this means: `dynamic_api_base
= api_base or self.authenticator.get_api_base() or os.getenv(...) or DEFAULT_GITHUB_COPILOT_API_BASE`, and
`get_api_base()` reads `endpoints.api` off the same cached file. LiteLLM already prefers the per-account
host over the generic default on every real request. The mismatch only bites a caller that goes around
LiteLLM entirely - which is what listing `/models` standalone necessarily is - so this task read
`endpoints.api` live rather than hardcoding either value, and used it directly.

## The real model list, and what is actually usable today

`GET {endpoints.api}/models` with `get_copilot_default_headers(token)` (LiteLLM's own helper, unmodified)
answered HTTP 200, 56 entries. Grouped by what actually matters for this rig's tiers
(`require_tool_calls: [code, review, reasoning, plan]`):

- **Usable now, chat, `tool_calls: true`, no opt-in required** (`policy.state: "enabled"` or no `policy`
  key at all): `gpt-5.6-luna` (328k context, reasoning_effort to `max`), `gpt-5.4-mini-free-auto`,
  `gpt-5-mini`, `kimi-k3` (1,048,576-token context - by far the largest of the set), `claude-haiku-4.5`,
  `gpt-4.1` / `gpt-4.1-2025-04-14`, four `mai-code-1.1-flash` id variants (Microsoft, `/responses`-only
  endpoint), plus the legacy always-on family with no `policy` key at all: `gpt-4o`, `gpt-4o-mini`, `gpt-4`,
  `gpt-3.5-turbo` and their dated variants.
- **Listed but gated**: most Claude (`claude-opus-4.7/4.8/5`, `claude-fable-5/5.1`, `claude-sonnet-5`) and
  Gemini (`3.5/3.6/3.7/3.8-flash`) entries, plus several GPT-5.x variants, all carry `policy.state:
  "disabled"` - the API states plainly this account has not opted into them; each needs a checkbox flipped
  at github.com/settings/copilot before it would answer anything but a policy error.
- **Not chat-routable**: two `text-embedding-3-small` variants and `text-embedding-ada-002` (`type:
  "embeddings"`), and `gpt-41-copilot` (`type: "completion"`, no `tool_calls`).
- **Preview/specialised, no clear fit for a general agent tier**: `copilot-search-a/b/c`, `exec-agent-a/b/c`,
  `trajectory-compaction` - all Fireworks-vendored, all `preview: true`, all narrow-purpose ("search-agent",
  "exec-agent" families) rather than general chat models.

The full raw response was captured during this session and is not reproduced verbatim here to keep this
file's evidence section reviewable; the id/policy/tool_calls table above was built directly from it.

## Capacity was silently zero, now it is a stated, reasoned six

Before this task, `providers.yaml` had no `capacity`, `model_capacity`, or `provider_rpm` entry for
`github_copilot` at all. `model-plan`'s `cap_for()` falls back to `capacity.get(prov, 0)` in that case -
zero, which happened to be safe only because nothing was deployed yet, not because anyone had decided a
number. The account's own token states `limited_user_quotas.chat: 200` resetting on a **monthly** cadence
(26.03 days measured to the stated reset, and GitHub's own docs confirm the sibling `completions: 2000`
figure is a per-month one). `capacity`/`model_capacity` in this policy are documented and consumed as
requests/day (`model-plan`'s `cap_for()`/`demote_unfit`/scoring code), so 200/month was converted to a
daily-equivalent, floored rather than rounded: 6. `provider_rpm.github_copilot: 3` was added alongside it -
not because a burst limit was measured, but because `share_account_rates` treats an unset `provider_rpm` as
"nothing to divide" rather than "assume the smallest possible number," and a personal, scarce, free seat is
exactly the case where silence must not default to unlimited.

Both were installed via `rig/.github-copilot-quota-is-monthly-not-daily.py` against the *live*
`/etc/litellm/providers.yaml` (read at install time, not the repo snapshot): confirmed present at lines 53
and 220 of the live file after install, a `.bak-github-copilot-quota-is-monthly-not-daily` backup exists and
differs from the post-install file, and a second run of the same script reports `already patched, nothing
to do` - idempotent, as required.

## What this task deliberately does not do

No `config.yaml` `model_list` entry was added, and `model-plan --apply --write` was not run. Which of the
usable models are worth actually routing into a tier is a judgement call about quality, tier fit, and how
hard to lean on a 6-requests/day personal seat - not a measurement - and another agent's work landed in
`config.yaml`'s adjacent area earlier tonight that the owner wants to review before this area is
re-planned. That candidate list, with the policy/tool_calls table in full, is filed separately in
docs/TASKS/proposed/ for that review.
