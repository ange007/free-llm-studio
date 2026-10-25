---
id: rig-model-2026-09-15-a-fallback-tails-calls-count-is-our-own-health-check-not-real-traffic
project: free-llm-studio
source: owner-report
severity: minor
depends_on:
  - rig-model-90-a-health-check-probe-can-silently-spend-a-providers-shared-quota
evidence:
  - "Owner-report starting point: the panel's Providers page showed llm7 (llm7.io) with 0 calls, prompting
    the question of whether it actually works. `providers-state.json` on the gateway (LXC 104,
    `192.168.1.162`), freshly written seconds before this was checked (2026-09-15, ~15:34 UTC), in fact
    read `{\"calls\": 3, \"failed\": 0, \"state\": \"working\"}` for llm7 at that instant - the page's own
    source of truth was not actually 0 when checked live. Both readings (0 and 3) can be true at different
    moments for the same reason documented below, which is what makes the number untrustworthy either way."
  - "llm7 is correctly wired into two real fallback chains, confirmed against the live `config.yaml`:
    `fast-fb1` (first of five fallbacks behind `fast`'s primary, `mistral/codestral-2508`) and `bulk-fb4`
    (third of four fallbacks behind `bulk`'s primary, `nvidia_nim/meta/muse-glimmer-30b`, itself behind
    `bulk-fb2`=mistral and `bulk-fb3`=openrouter). `router_settings.fallbacks` at `config.yaml:897-1125`
    lists both chains in full. This is not registry-only routing (the failure mode `rig-model-76` found
    elsewhere): the deployment blocks are real, `model: openai/codestral-latest`, `api_base:
    https://api.llm7.io/v1`, `api_key: os.environ/LLM7_API_KEY`."
  - "A live direct call to `https://api.llm7.io/v1/chat/completions`, replicating `provider-state`'s own
    `probe()` request shape exactly (`model: codestral-latest`, `max_tokens: 10`, the real `LLM7_API_KEY`),
    answered immediately: `usage: {'prompt_tokens': 5, 'completion_tokens': 10, 'total_tokens': 15}`,
    text `\"It looks like you're asking if I'm ready\"`. llm7 is not broken; it answers end to end, right
    now, with the model the config actually routes to."
  - "`LiteLLM_SpendLogs`, queried directly over the last 7 days: every successful row naming llm7's model
    string (`openai/codestral-latest`, the only deployment anywhere in `config.yaml` that uses this exact
    string) carries `api_key = litellm_proxy_master_key`, `call_type = acompletion`, `user =
    default_user_id`, and a tiny token count (10-15 total) - the signature of a one-line ping, not an
    application's request. 79 such rows exist across the 7-day window (29 on 09-08, 41 on 09-10 alongside
    101 failures the same bad day, then 2-3 a day since, including 3 today). Not one of the gateway's real
    per-app/per-user virtual keys (the hashed keys carrying 91-7469 calls each over the same window) ever
    produced a row attributed to llm7. `bulk-fb4`, logged under its own alias name on the two occasions the
    `bulk` chain fell through far enough to try it (2026-09-11), failed both times and produced zero
    successes under that name. `fast-fb1` never appears as an alias name at all in the 7-day window, because
    `fast`'s primary essentially never fails (2 failures total in 7 days, both 2026-09-10)."
  - "The master-key traffic is `devtools-stacks/litellm/llm-verify`: a diagnostic that calls
    `http://localhost:4000/v1/chat/completions` with the gateway's own master key for a fixed list of
    aliases including `fast` and `bulk` (`llm-verify:35-37`), to answer \"does this lane still resolve\" -
    not to serve a request on anyone's behalf. When it happens to run at a moment `fast` or `bulk`'s primary
    is briefly unwell, the fallback lands on llm7 and LiteLLM logs a real completion under the *resolved*
    model string (`openai/codestral-latest`) rather than under the alias that was actually asked for
    (`fast`/`bulk`) - which is also why grepping spend logs for the alias name under-counts real fallback
    activity for every chain, not just llm7's."
acceptance: "the Providers page's `calls` figure for a provider distinguishes real application traffic from
  the gateway's own master-key diagnostic traffic (`llm-verify` and anything else authenticating as
  `litellm_proxy_master_key`) - either by excluding master-key rows from `provider-state`'s `spend_today()`
  count, or by keeping both numbers and labeling which is which. Verified by re-running `provider-state
  --print` after the change and confirming llm7 (or any other chain-tail provider whose only spend-log rows
  are master-key rows) reads as `waiting` with an honest note rather than `working` with a `calls` count
  that is 100% internal health-check noise."
generated_by: owner-report
priority: P2
estimate_h: 1.5
triage: "provider-state `spend_today()` ~222-262 does not exclude/label master-key llm-verify rows (2026-10-13)"
---

# A fallback tail's `calls` count can be our own health check, not real traffic

## What was asked

The owner saw llm7 at 0 calls on the Providers page and asked whether it actually works. `rig-model-90`
(this session, done) had already fixed a related but different bug: a *direct*, off-gateway probe silently
spending llm7's shared daily quota with nothing in `LiteLLM_SpendLogs` to explain the eventual 429. That fix
made quota accounting honest; it said nothing about whether llm7 carries real routed traffic, which is the
question this task answers.

## llm7 is wired, and it works

`config.yaml`'s `router_settings.fallbacks` lists llm7 twice: as `fast-fb1`, the very first fallback behind
`fast`'s primary (`mistral/codestral-2508`), and as `bulk-fb4`, three fallbacks deep behind `bulk`'s primary
(`nvidia_nim`) and two others. Both are real deployments with a real key, not a registry-only entry of the
kind `rig-model-76` found elsewhere in this same registry. A live call replicating `provider-state`'s own
probe shape exactly - direct to `https://api.llm7.io/v1/chat/completions`, `model: codestral-latest`, the
real key - answered immediately with a real completion. There is no live problem with the provider itself.

## But the `calls` count that made the owner ask is not measuring what it looks like it measures

Querying `LiteLLM_SpendLogs` directly settles what the Providers page cannot: in the last 7 days, **every**
row that resolves to llm7's model string carries `api_key = litellm_proxy_master_key` - never one of the
gateway's real per-app virtual keys, which together carried tens of thousands of calls to other providers in
the same window. That signature, plus the 10-15 total token size of every one of those rows, matches
`llm-verify` exactly: a hand-run diagnostic that pings `fast`, `bulk`, and eleven other aliases through the
gateway with the master key to answer "does this lane still resolve", nothing more. It is not, and was never
meant to be, a source of real traffic.

`fast`'s primary is healthy enough (2 failures in 7 days) that real, virtual-key traffic almost never fails
over past it - `fast-fb1` (llm7) does not appear as a named row even once in the window. `bulk`'s chain did
fall through to `bulk-fb4` twice, both times unsuccessfully. So llm7's honest answer to "how much real
application traffic have you carried this week" is zero - not because it is broken or badly routed, but
because it sits, by design (`providers.yaml`'s caps on it - 40 rpm, 1,200 requests/day, 1,000,000 tokens/day
- read as a deliberately narrow, standby-shaped allowance, not a primary-shaped one), behind primaries that
rarely need it.

What is misleading is that the Providers page's `calls` number cannot tell the difference between that
honest zero and the handful of times `llm-verify` has been run and happened to catch a primary in a bad
moment. At the instant this was checked live, `providers-state.json` actually read `calls: 3` for llm7 -
not 0 - purely because `llm-verify` had apparently run earlier the same day and one of its pings fell
through. Neither 0 nor 3 is a lie, and neither tells the owner what they were actually asking: whether real
work is flowing to this provider. It is not, and the page has no way to say so.

## Why this was not fixed live

The fix belongs in `provider-state`'s `spend_today()` (`devtools-stacks/litellm/provider-state:184-240`),
which would need to either exclude `api_key = 'litellm_proxy_master_key'` rows from the count or split them
out with their own label - a real behavior change to a script this rig depends on for every provider's
state, not a scoped, obviously-safe edit to make inside an investigation. It also is not specific to llm7:
any chain-tail provider whose only exposure is `llm-verify`'s own diagnostic traffic would read the same
false "working, N calls" story. Left for a follow-up with its own verification pass rather than folded into
this one.
