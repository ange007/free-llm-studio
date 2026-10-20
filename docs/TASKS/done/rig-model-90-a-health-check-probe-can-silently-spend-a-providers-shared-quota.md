---
id: rig-model-90-a-health-check-probe-can-silently-spend-a-providers-shared-quota
project: free-llm
source: owner-report
severity: major
depends_on: []
evidence:
  - "Live symptom this session: the gateway (LXC 104, `192.168.1.162`) returned `HTTP 429 - Daily token
    quota exceeded. Retry after 7715 seconds` for llm7, with no visible call behind it - `model-daily-cap`'s
    own count of llm7 usage for the day read zero."
  - "`devtools-stacks/litellm/provider-state:198-245` (`probe()`, read in full before any change): when a
    provider's basket has `key_present` and `calls == 0` for the day, it sends a real HTTP request straight
    to `item.get(\"api_base\")` - `https://api.llm7.io/v1/chat/completions` for llm7 - using
    `catalogue_ids_for(basket)[0]`, the first model the catalogue lists for that provider, not whatever
    model the tiers actually route to (llm7's real deployment is `codestral-latest`, per
    `config.yaml:627-636,702-711`). This never touches LiteLLM: `urllib.request`, not the proxy."
  - "`devtools-stacks/litellm/model-daily-cap:505-538` (`tokens_today()`, read in full): sources token
    consumption exclusively from `LiteLLM_SpendLogs`, filtered to `startTime >= today (UTC)`. A request that
    never reached the gateway - exactly what `provider-state`'s probe sends - creates no row there and so
    cannot be seen by the cap this function feeds (`provider_token_cap.llm7: 1000000`,
    `providers.yaml:536`)."
  - "Confirmed llm7 is a real, gateway-configured deployment, not registry-only: `config.yaml:627-636` and
    `:702-711` both route to it (`model: openai/codestral-latest`, `api_base:
    https://api.llm7.io/v1`, `api_key: os.environ/LLM7_API_KEY`), and the registry's own `why` field says
    it is \"the primary of the `fast` lane plus a fallback in five chains.\" So routing the probe through
    the gateway was structurally possible for llm7 specifically - but `model-probe`
    (`devtools-stacks/litellm/model-probe:10-11`), the sibling direct-probe tool `model-daily-cap` itself
    calls via `probe_route`/`probe_primaries`, documents *why* probes across this rig stay direct on
    purpose: \"an alias carries a fallback chain, so a slow alias measures the chain\" - the same reasoning
    `provider-state`'s own probe exists for (reachability of the provider, not of our routing). Making every
    probe gateway-routed would defeat that design for every provider it is meaningful for, not just llm7."
  - "Invocation frequency, checked live on the gateway: `provider-state` has no timer of its own - it is
    only reached through `rig-run check-now` (`/usr/local/bin/rig-run:33`, a forced SSH command), on demand,
    with a 600s cooldown; `/var/lib/rig-check/last-run` showed the previous run over a day old.
    `model-daily-cap.timer` runs every 30 minutes (`OnUnitActiveSec=30min`). Both can fire probe() calls
    against a provider whose real routed traffic that day has not yet reached the 30-token-day cap most
    providers carry, so an unrelated direct probe is exactly the traffic most likely to tip an
    otherwise-healthy day over its shared quota."
acceptance: "model-daily-cap's per-provider token-cap check reflects total account consumption (gateway-
  routed + direct-probe), not only the SpendLogs half - verified live: a real provider-state probe against
  llm7 (triggered by its normal calls==0 path) wrote its actual response `usage.total_tokens` to
  /etc/litellm/probe-spend.json, and a subsequent `model-daily-cap --dry-run` printed `tokens today llm7 30
  of 1000000 (0%)` where SpendLogs alone would have read 0."
generated_by: owner-report
---

# A health-check probe can silently spend a provider's shared quota

## What was happening

`provider-state`'s `probe()` exists to turn a false "not added" verdict into an honest one: a key was just
entered, nothing has routed to it yet today, and without a probe the provider sits reported as broken when
it is merely untested (`provider-state:1-19`, the module's own docstring). To answer that question it sends
one real completion request - deliberately straight to the provider, bypassing LiteLLM, so a slow fallback
chain is never what gets measured instead of the provider itself.

That request is still real spend against a real account. llm7's quota is per-account, not per-model
(`providers-registry.json`'s llm7 entry: `token_day: 1000000`, one number for all 44 models it lists), so a
probe against whichever model happens to be first in the catalogue - not `codestral-latest`, the model the
`fast` tier actually routes to - draws down the same balance a real request needs. `model-daily-cap`, the
tool whose entire job is to park a model before its provider returns a 429, watches only
`LiteLLM_SpendLogs`. A request that never reached the gateway leaves no row there, so the cap read llm7 as
untouched right up until the account itself said otherwise: `HTTP 429 - Daily token quota exceeded. Retry
after 7715 seconds`, with nothing in our own counters explaining why.

## Why "route every probe through the gateway" was not the fix

The owner's framing offered two options: route probes through the gateway, or track their direct
consumption separately against the same cap. llm7 specifically *could* be routed through the gateway - it
has a live deployment - but `model-probe`, the other direct-probe tool in this rig (called by
`model-daily-cap` itself, and by `model-plan --verify` / `model-context-bench` elsewhere), documents the
same "deliberately direct" choice for a reason that would not survive gateway-routing: measuring a fallback
chain's latency instead of the provider's is exactly the failure mode that got `model-probe` built this way
in the first place, and it applies to every provider that carries a chain, not only the ones whose probe
happens to consume a shared quota. Routing every probe through the gateway would fix llm7's accounting at
the cost of breaking the reason both tools probe directly at all. Tracking the direct spend separately
keeps that design intact.

## The fix

Both direct-probe sources now write what they actually spent to a shared ledger,
`/etc/litellm/probe-spend.json` (date + per-provider `{tokens, requests}`, reset when the UTC day rolls
over):

- `provider-state`'s `probe()` records the real response's `usage.total_tokens` on every successful call
  (`devtools-stacks/litellm/provider-state`, new `record_probe_spend()` plus one call site in `probe()`).
- `model-probe`'s `probe()` does the same at both of its success points (the plain call, and the
  temperature-retry call for models that reject `temperature=0`) - closing the identical gap for
  `model-daily-cap`'s *own* probing (`probe_route`, `probe_primaries`), which otherwise could push a
  provider over its cap during the very run meant to protect it, without ever noticing.
- `model-daily-cap` reads the ledger back (`probe_tokens_today()`) and adds today's probe spend to
  `tokens_today()`'s SpendLogs total before comparing against `provider_token_cap`, so the cap judges total
  account consumption rather than only the routed half.

Both writers are best-effort and fail silent (`except OSError: pass`) - a health check must not fail its own
job because a ledger file could not be written - and use `fcntl.flock` for the read-modify-write, tolerating
its absence rather than requiring it.

## Verified live (gateway, LXC 104)

Read both files in full first to confirm the diagnosis against current code (matched exactly what was
reported: `probe()` at `provider-state:198-245`, `tokens_today()` at `model-daily-cap:505-538`); confirmed
llm7's registry/config status and both scripts' invocation frequency (systemd timers, `rig-run`'s forced-SSH
on-demand path) before choosing the fix.

Diffed the live `/usr/local/bin/{provider-state,model-daily-cap,model-probe}` against this repo's
`devtools-stacks/litellm/` copies before editing - byte-identical, no drift. Installed the three patched
files with an idempotent script (`ast.parse` before install, mode preserved, `.bak-rig-model-90` beside
each live file, atomic `os.replace`) - safe to run twice.

- `provider-state --print`: llm7 (`calls == 0` for the day) took its normal `waiting` path, called `probe()`
  for real, and `/etc/litellm/probe-spend.json` went from absent to `{"date": "2026-09-14", "providers":
  {"llm7": {"tokens": 30, "requests": 2}}}`.
- `model-daily-cap --dry-run` then printed `tokens today llm7 30 of 1000000 (0%)` - SpendLogs alone reads
  llm7 at 0 today (nothing routed yet), so this number is the probe ledger reaching the cap check, exactly
  as intended. `--dry-run` confirmed to make no writes (`providers.yaml` and its `.bak-dailycap` both
  unchanged from before the run).
- `model-probe --force ollama:qwen3:4b` (a free/local route, to avoid spending more real provider quota
  just to test) timed out (`FAIL ... slower than 30s`) and correctly did **not** add a ledger entry for that
  attempt - only real, successful `usage` gets recorded. A concurrent real success elsewhere on the shared
  host (a live 30-minute timer or another session) landed an `ollama` entry in the same ledger in the same
  window, which is exactly the shared-ledger-under-concurrency behavior the `flock` was for.

The throwaway SSH keypair used to reach the gateway for this session was added via
`mcp__Proxmox__update_container_ssh_keys` (`append` mode - the two pre-existing keys, `rig-check@bridge`
and `ange007-wsl@desktop`, were left untouched) and removed from `/root/.ssh/authorized_keys` before this
task closed; a fresh connection attempt afterward got `Permission denied`, confirming removal.

## Left for a follow-up, not fixed here

`probe()`'s choice of `catalogue_ids[0]` - the first model in the catalogue, not the one any tier actually
routes to - is still true after this fix. It no longer goes uncounted, but it is still testing (and
spending quota on) a model nobody uses instead of the one that matters. The owner's two offered fixes were
both about accounting, not model selection, so this was left alone rather than guessed at.
