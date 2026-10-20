---
id: rig-model-2026-09-16-github-copilot-worth-routing
project: free-llm
source: measurement
severity: minor
evidence:
  - "Full detail, refresh mechanism and per-account-host finding are in
    docs/TASKS/done/rig-model-2026-09-16-github-copilot-token-refresh-and-the-real-model-list.md. This
    file is the routing half only: which of the 56 models GitHub's own `/models` endpoint lists (measured
    live 2026-09-16, account `ange007`, `sku: free_limited_copilot`) are worth naming in `config.yaml`,
    given the account's own stated monthly budget of 200 chat requests (`limited_user_quotas.chat`,
    confirmed monthly by a 26.03-day measured gap to `limited_user_reset_date` and corroborated by GitHub's
    own docs for the sibling `completions: 2000` figure)."
  - "`providers.yaml` already carries `capacity.github_copilot: 6` and `provider_rpm.github_copilot: 3`
    (installed this session, `rig/.github-copilot-quota-is-monthly-not-daily.py`) - a shared, provider-wide
    ceiling. `config.yaml` has zero `github_copilot/*` deployments; nothing routes to this provider yet, so
    the 6/day figure is currently unspent by definition."
  - "Candidate models, immediately usable (no `policy` gate, or `policy.state: \"enabled\"`), `type:
    \"chat\"`, `supports.tool_calls: true` - required by this rig's `require_tool_calls: [code, review,
    reasoning, plan]`:
    id=kimi-k3, context=1,048,576 prompt+output tokens combined (`max_prompt_tokens` 917504 +
      `max_output_tokens` 131072), reasoning_effort [low, high, max], vendor Moonshot AI, model_picker_category powerful;
    id=gpt-5.6-luna, context 328000, reasoning_effort up to max, vendor OpenAI, model_picker_category
      lightweight (despite the name - GitHub's own categorisation, not this rig's judgement);
    id=gpt-5-mini, context 264000 (128000 prompt), reasoning_effort [low, medium, high], vendor Azure
      OpenAI, endpoints include both /chat/completions and /responses;
    id=gpt-4.1 (canonical id; version gpt-4.1-2025-04-14), context 128000, vendor Azure OpenAI, no
      reasoning_effort field (non-reasoning model);
    id=claude-haiku-4.5, context 200000 (128000 prompt), vendor Anthropic, supports vision and a thinking
      budget but no reasoning_effort enum;
    id=gpt-5.4-mini-free-auto, context 400000 (272000 prompt), reasoning_effort [none..xhigh], vendor
      OpenAI, /responses-only;
    id=mai-code-1.1-flash (+3 sibling ids mai-code-1-flash-4th/-secondary/-tertiary, same capabilities,
      apparently load-balanced copies), context 256000, vendor Microsoft, /responses-only, terms field
      empty (no enablement text shown, unclear if this means always-on or an artifact)."
  - "Candidates explicitly NOT recommended without a separate account action: every `policy.state:
    \"disabled\"` entry (most Claude and Gemini models, several GPT-5.x variants) - the API states this
    account has not opted in; routing them now would only produce a policy-rejection error at call time,
    not a usable deployment."
  - "Candidates NOT recommended for general tiers regardless of policy state: `copilot-search-a/b/c`,
    `exec-agent-a/b/c`, `trajectory-compaction` (all `preview: true`, narrow-purpose Fireworks models, no
    evidence they behave as general coding/reasoning assistants); the legacy `gpt-4`/`gpt-3.5-turbo`/`gpt-4o`
    family (usable, no policy gate, but pre-2024 quality tier, likely well below `min_quality: 55` on this
    rig's measured scale and available with no premium-request cost concern only because they are the
    oldest models GitHub still serves); the two embeddings ids and the one `completion`-type id
    (`gpt-41-copilot`) are a different `mode` entirely and out of scope for chat tiers."
acceptance: "Not yet met - this is the open half. Whoever picks this up decides: (a) which of the candidate
  models above (if any) get a config.yaml model_list entry, using `litellm_params: {model:
  \"github_copilot/<id>\"}` with no separate api_key line (the native provider manages its own OAuth via
  the same Authenticator, confirmed by reading chat/transformation.py - it does not read a
  litellm_params.api_key at all for this provider); (b) whether one model or several should be named, given
  the shared 6/day provider-wide cap (naming several does not multiply the budget - `provider_request_cap`
  entry_request_cap()/capacity accounting in model-plan is per-provider, not per-model, for this kind of
  cap); (c) run `model-plan --check` first to see where a github_copilot deployment would actually land in
  each tier's chain before `--apply --write`, since a 6-requests/day, tool-call-capable, huge-context model
  like kimi-k3 could plausibly rank as a strong secondary/tertiary fallback rather than a head, which is
  probably the right place for a scarce personal seat regardless of the model's raw quality."
generated_by: measurement
proposed_on: 2026-09-16
completed_on: 2026-10-04
---

> **Closed 2026-10-04 by the owner's decision "connect Copilot fully, as last hope and in the `lead` lane"** (code:
> `copilot_quota.py`, `provider-discover`, `model-plan`'s `last_hope:`). The three open questions were settled
> this way: (a) every chat model the account's own `/models` lists with tool calls and `/chat/completions` is in the
> catalogue, and the best two by the quality index enter a lane (kimi-k3, gpt-5-mini); (b) the budget is the
> token's own, shared by all of them, so only two are named per lane; (c) they are never a head or a middle link:
> the LAST links of `lead`, and a link of `last-chance` after the free links. The 6/day and 3/min figures this file
> mentions are gone from `providers.yaml`; the capacity is derived from the token (monthly chat requests left
> above the owner's 30% reserve, spread over the days to the reset).

# 56 models, a monthly budget of 200, and which ones are worth a config.yaml line

This is the deliberately-deferred half of tonight's `github_copilot` work. The token-refresh mechanism, the
per-account-host finding, and the full model list are proven live and written up in
docs/TASKS/done/rig-model-2026-09-16-github-copilot-token-refresh-and-the-real-model-list.md. What is left
is a judgement call this file exists to sharpen, not make: which models are worth naming as real
`config.yaml` deployments, and whether to run `model-plan --apply --write` to actually route to them.

## Why this is a judgement call and not a measurement

Two things this task did not have going for it:

1. **The budget is real and small.** `limited_user_quotas.chat: 200` resets monthly, not daily - measured
   as a 26.03-day gap to the account's own `limited_user_reset_date`, and corroborated by GitHub's own
   public docs stating the sibling `completions: 2000` figure is a per-month one. `providers.yaml` now
   states this as `capacity.github_copilot: 6` (requests/day, floored from 200/30). That is a hard ceiling
   shared across every model this provider ever serves - naming five models in `config.yaml` does not give
   the account five times the budget, it gives five ways to spend the same six.
2. **Another agent's work landed in `config.yaml`'s adjacent area earlier tonight.** The owner asked
   explicitly not to run a re-plan here until that wiring decision has been reviewed, so this file stops at
   the candidate list and the reasoning behind it, and leaves `--apply --write` for whoever does that
   review.

## The candidate models, with what GitHub's own API says about each

| id | context (prompt+output) | reasoning_effort | vendor | notes |
|---|---|---|---|---|
| `kimi-k3` | 1,048,576 total (917,504 prompt) | low, high, max | Moonshot AI | by far the largest context of any candidate; `model_picker_category: powerful` |
| `gpt-5.6-luna` | 328,000 | none..max | OpenAI | `model_picker_category: lightweight` per GitHub, despite the name |
| `gpt-5-mini` | 264,000 (128,000 prompt) | low, medium, high | Azure OpenAI | both `/chat/completions` and `/responses` |
| `gpt-4.1` | 128,000 | (none - not a reasoning model) | Azure OpenAI | `structured_outputs: true` |
| `claude-haiku-4.5` | 200,000 (128,000 prompt) | (thinking budget, no enum) | Anthropic | vision-capable |
| `gpt-5.4-mini-free-auto` | 400,000 (272,000 prompt) | none..xhigh | OpenAI | `/responses`-only |
| `mai-code-1.1-flash` (+3 sibling ids) | 256,000 | low, medium, high | Microsoft | `/responses`-only, empty `terms` field |

All seven carry `supports.tool_calls: true` and either no `policy` key or `policy.state: "enabled"` -
nothing here needs an account-side opt-in click before it can be tried.

Everything else listed by the API is either policy-gated (`state: "disabled"` - would need
github.com/settings/copilot changed first, out of this rig's control), a narrow preview/agent-specialised
model with no evidence it behaves as a general assistant, an embeddings/completion-mode entry (different
`mode`, not a chat tier candidate), or a pre-2024 legacy model available by default but likely below this
rig's measured `min_quality: 55` floor.

## What the next pass should decide

- **How many models, not just which.** One deployment concentrates the whole 6/day budget behind a single
  model's behaviour; several spreads it thinner per model but gives `model-plan` more to choose from per
  tier. Given the budget is this small, a single well-chosen model (`kimi-k3` for its context size and
  `powerful` category, or `gpt-5.6-luna` for its `max` reasoning effort) as one more fallback position -
  not a head - is probably the shape that fits a scarce personal seat, but that is exactly the call this
  file is deferring.
- **Credential shape.** `chat/transformation.py`'s `GithubCopilotConfig.__init__` takes an `api_key`
  parameter but `_get_openai_compatible_provider_info` only ever calls
  `self.authenticator.get_api_key()` for the actual outgoing token - it does not read a
  `litellm_params.api_key` the way a normal API-key provider would. A `config.yaml` entry needs nothing
  beyond `litellm_params: {model: "github_copilot/<id>"}`; adding an `api_key` line would be inert at best.
- **Where in the chain, not just whether.** `model-plan --check` (not `--apply --write`) is the safe next
  step - it shows where a candidate would land in each tier's chain without installing anything, and would
  answer whether a 6/day model even survives `model-plan`'s own capacity-based demotion against providers
  with thousands of requests/day of headroom.
