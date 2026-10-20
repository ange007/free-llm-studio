# Replacing LiteLLM: what the gateway needs and what the candidates offer

Status: research, read-only. Nothing was installed or changed on any host. Live facts were read on LXC 104
on 2026-10-04 (`/etc/litellm/config.yaml`, systemd properties); candidate facts come from the vendors' docs and
the GitHub API the same day. Vendor benchmarks are marked as such. No key or token appears here.

## 1. The earlier discussion

There was no decision to replace LiteLLM, only a parked question. What the repo holds:

| Where | What it says |
|---|---|
| `docs/TASKS/proposed/rig-model-2026-09-30-bifrost-versus-litellm-measured.md` (owner, 2026-09-30, added in 00b6d13 (archive: «file: three analysis tasks - Langfuse traces, Bifrost vs LiteLLM…»)) | Bifrost "claims failover, OpenAI-compatible routing and a smaller footprint". Asks for a feature map, a replayed-traffic A/B (RSS over 6 h, p50/p95, tool-call pass-through), a port estimate and a go/no-go with numbers. "No switch without the owner." Still proposed, never run. |
| `docs/TASKS/proposed/rig-model-2026-09-30-more-capacity-from-the-providers-we-already-have.md`, line 48 | "Not adopted: ... gateways (Bifrost, Portkey, FreeLLMAPI) duplicate what the rig and LiteLLM + model-plan already do." A one-line dismissal from a search pass, not an analysis. |
| `docs/research/2026-09-27-small-models-in-rooms.md`, line 422 | A Portkey blog link about FrugalGPT cascade routing, not about the gateway. |
| `docs/TASKS/proposed/rig-host-2026-09-23-every-gateway-restart-is-a-full-outage-for-its-whole-drain.md` | Not a replacement, but the same pain: Option A (hand over between two processes behind a front) and Option B (`store_model_in_db`, declined 2026-09-22). |

GoModel, TensorZero, one-api, new-api, Helicone and Envoy AI Gateway appear nowhere in the repo. So GoModel
"appearing in our searches" happened in a session, not in a file: this document is the first written comparison.

## 2. What the gateway needs

Read from the live config (LiteLLM 1.99.0, 86 `model_list` rows, about 38 lane names, 9 callbacks) and the code
in `devtools-stacks/litellm/`.

| Need | How it is met today | Hard for a replacement because |
|---|---|---|
| Lanes: a name resolving to ordered model groups with fallbacks | `model_list` rows named `<lane>` and `<lane>-fbN`, `router_settings.fallbacks` chains, written by `model-plan`, `model-repair`, `model-widen`, `model-autoroute` (seven writers of config.yaml) | The candidate must define a server-side named lane with an ordered chain; clients must not need to send fallbacks. |
| `lead_gate`, `last_chance_gate` (98 and 97 lines) | `async_pre_call_hook`, admit by key alias, fail-closed 403 | Needs a pre-request hook that sees the key alias. |
| `strip_thinking` (396 lines) | pre-call (raise max_tokens, lower reasoning effort), post-call (strip tool markup, trim arguments to the schema), deployment-level hook (reasoning off per model family) | Needs request and response mutation, including per resolved deployment. |
| `lane_wait` (321) | Wraps `Router.acompletion`; when the whole chain failed, sleeps to the earliest return and walks the chain again | LiteLLM-internal: reads `router.cooldown_cache`. A candidate needs its own cooldown state exposed. |
| `cooldown_bound` (202) | Wraps `CooldownCache.add_deployment_to_cooldown`, bounds a provider's retry-after (a 19.8-day cooldown happened) | Needs a cooldown the operator can cap. |
| `local_window` (204) | Patches `litellm.model_cost` so the pre-call context check works for Ollama | Needs a per-deployment context-window pre-check. |
| `stream_deadline` (145), `chain_deadline` (306) | Per-link wall clock on a stream with no first answer; 240 s wall clock over the whole chain | Needs a hook that can abort a stream before the first chunk and fall back. |
| `quota_gate` (506) | `async_filter_deployments`: drops spent providers (OpenRouter `:free`, Cloudflare, Copilot monthly share, paused providers) from the candidate list | Needs a candidate-filtering hook, or live config edits. |
| Virtual keys and spend log | One key alias per room, `max_budget` on the last-chance key; `LiteLLM_SpendLogs` in Postgres through Prisma, 30 d retention; read by room-failures, usage, `model-daily-cap`, `model-guard` and the panel | The spend-log schema is read by about a dozen tools; they would be rewritten or fed an adapter. |
| Providers | Live rows: NIM 32, Gemini 27, Groq 7, Ollama 7, GitHub Copilot 4, OpenAI-compatible 9 (LLM7 6, Cloudflare 3). Mistral, OpenRouter, Cohere and OpenCode are in providers.yaml and the repo copy but have no live row at this moment (paused or pruned) | Copilot needs an OAuth device-flow token the gateway refreshes (`copilot-signin`, `copilot_quota.py`). |
| Streaming and tool calls for OpenHands | `stream: false` in the room SDK today, 300 s per attempt, 5 retries; tool calls pass through with `modify_params` and `drop_params` | Tool-call pass-through must be proven per upstream. |
| `/v1/models` | Lists lanes; kept advertising a cooled lane (known gap) | A lane must appear as a model id. |
| Reload | `model-plan` writes config.yaml, `litellm-reload` restarts; drain p50 87 s, p90 150 s (stop limit 150 s); new connections refused for the whole drain; `/model/new` and `/config/update` refuse unless `store_model_in_db` | The need is a reload that refuses nothing and cuts nothing. |

## 3. Pain points with LiteLLM (git log and docs)

| Pain | Evidence |
|---|---|
| Memory growth | About 450-530 MB/h under traffic, OOM-killed (6cf377b (archive: «fix: the gateway leaks memory and a deferred reload never fires»), 2026-09-29); now `MemoryMax=4608M` plus `litellm-memory-watch`. Live RSS 850 MB about 20 min after a start. |
| Prisma query engine | Engine child grew to 6.6 GB in ten minutes and took down CT 104 (01de324 (archive: «fix: a runaway Prisma engine takes down the proxy, not the gateway…»)); `MemoryMax` plus `litellm-engine-watch` (947c18d (archive: «feat: a growing Prisma engine is photographed, and an OOM-kill of the…»)); the `_Prisma__engine` attribute bug crash-looped the gateway every 2-3 minutes (8881cdb (archive: «rig-model-2026-09-14: fix the Prisma reconnect attribute bug…»)); a local hand patch to `prisma_client.py`, still open upstream. |
| Local patches on upstream code | Two hand patches (`prisma_client.py`, `types/router.py`) that an upgrade drops; `litellm-local-fixes` re-applies them (aa38122 (archive: «fix: the two local LiteLLM fixes survive an upgrade»)). |
| Restarts | Every config change is a restart: refused connections for the drain (p50 87 s), cuts at the 150 s wall; days with 428-2231 s of downtime; an elaborate deferral layer in `litellm-reload`. |
| No hot config | `/model/*` and `/config/update` need `store_model_in_db`, a second source of truth next to seven writers (declined 2026-09-22). |
| Cooldown semantics | Provider retry-after unbounded (19.8-day cooldown, 1b6efc9 (archive: «fix: a provider's cooldown is bounded, seen, and its quota withdrawn…»)); cooldown only in process memory; no endpoint lists it; `/v1/models` advertises a cooled lane. |
| Fallback chain behaviour | Chain gives up two hops in with three left (7c49255 (archive: «file: fallback chain gives up two hops in with three deployments…»), 51e93b5 (archive: «rig-model-2026-09-15: fix the message-erasure bug behind a fallback…») message erasure); `RouterRateLimitError` loses chain context (patch); no wall clock over a chain (chain_deadline); LiteLLM never waits for a lane's earliest return (lane_wait): 39% of 7,950 requests in one night answered 429. |
| Timeouts | `timeout` is per read, not wall clock: a streamed call thinks for 8 minutes (stream_deadline). |

Most of the nine callbacks (about 2,000 lines) exist to bolt missing behaviour onto LiteLLM's router. That is the
real cost to weigh: a replacement must either offer these natively or take a rewrite of them.

## 4. Comparison matrix

Stars and dates from the GitHub API on 2026-10-04. Memory and latency figures: "V" = vendor claim, "I" =
reproducible benchmark by a competitor (EnterPilot, mock backend, c7i.large). Neither was measured by us.

| | LiteLLM 1.99 (now) | [Bifrost](https://github.com/maximhq/bifrost) | [GoModel](https://github.com/ENTERPILOT/GoModel) | [Portkey OSS](https://github.com/Portkey-AI/gateway) | [Envoy AI Gateway](https://github.com/envoyproxy/ai-gateway) | [new-api](https://github.com/QuantumNous/new-api) | [TensorZero](https://github.com/tensorzero/tensorzero) |
|---|---|---|---|---|---|---|---|
| Language, licence | Python, MIT | Go, Apache-2.0 | Go, MIT | TypeScript, MIT | Go, Apache-2.0 | Go, AGPL-3.0 | Rust, Apache-2.0 |
| Stars, last push | n/a | 8.5k, 2026-10-04; `transports/v2.2.5` on 2026-10-02 | 1.2k, 2026-10-04; v0.1.99, created Dec 2025 | 13.1k | 2.2k, 2026-10-02 | 49k, 2026-10-01 | 11.7k, **archived** June 2026 |
| Hot reload | No (restart) | Yes with the DB config store (UI/API, no restart); `config.json` edits need restart; a hash reconciles file vs DB ([docs](https://docs.getbifrost.ai/quickstart/gateway/setting-up)) | Config versioned and immutable, dashboard and API; file reload not confirmed | Config objects with "hot reload" per its README | Kubernetes resources, live | Admin UI, DB | Yes (claimed) |
| Fallback chains | Server side, ordered, `router_settings.fallbacks` | Per request `fallbacks` array; server-side chains through Routing Rules (v2.0+, OSS): weighted targets plus ordered fallbacks, CEL conditions ([docs](https://docs.getbifrost.ai/providers/routing-rules)) | Failover, retries, circuit breaker, model aliases; chain syntax unverified | Fallback and load-balance config per request or config id | Backend priority and failover in routing resources | Channel priority and retry | Yes (variants, fallbacks) |
| Per-model rate limits and cooldowns | `rpm`/`tpm` per row, router cooldown (patched by us) | Rate limits only on virtual keys (tokens and requests per period); a 429 rotates keys with backoff; no per-upstream-model cooldown found ([docs](https://docs.getbifrost.ai/features/governance/virtual-keys)) | Scoped limits per user path, provider or model, concurrency caps, saturation-aware routing | Retries; limits mostly enterprise | Token-based rate limits (Envoy) | Per channel | Granular limits with tags |
| Plugin or middleware | Python callbacks, 9 in use | Native Go `.so` plugins; hooks PreRequest, PreLLM, PostLLM, HTTP pre/post, per stream chunk; exact Go version match, Linux only, build on the target ([docs](https://docs.getbifrost.ai/enterprise/custom-plugins)); the page sits under "enterprise" in the docs tree, OSS availability must be confirmed | Guardrails; plugins "planned" for v0.2.0 | 40+ guardrails, plugin hooks | Envoy filters, ext_proc (any language) | No | Plugin/middleware claimed |
| Virtual keys and budgets | Yes, per-key alias, `max_budget` | Yes: budgets with reset durations, per-provider model allow/deny, teams and customers | Yes: keys bound to user paths and labels, hard caps | Largely hosted or enterprise | Via Envoy auth and limits | Yes (tokens, quotas) | Keys and budgets |
| Spend log store | Postgres through Prisma | SQLite or Postgres 16+ (config store and optional log store) | SQLite, Postgres or MongoDB | Hosted for full logs | Prometheus/OTel | MySQL, Postgres, SQLite | Postgres or ClickHouse (required) |
| GitHub Copilot | Yes (device flow, our `copilot-signin`) | `github-copilot/<model>` listed; device-flow refresh not verified | Not found | Not found | No | Not verified | No |
| NIM, Mistral, Gemini | Yes | Mistral, Gemini, Groq, OpenRouter, Cohere, Ollama listed; NIM and Cloudflare not listed (a custom OpenAI-compatible provider would carry them) | NIM and Mistral mentioned in docs; Gemini, Groq, Ollama listed; 34 providers | 45+ providers, Mistral, Gemini, Cohere | Via OpenAI-compatible backends | Wide | 19+ providers |
| Memory, latency | RSS 0.85-4.5 GB live; 30 ms p50, 2.3 GB (I) | 120-204 MB (V and I), about 2.5 ms p50 (I); the same competitor run saw 2.x lose about 20% throughput against 1.x | 37 MB, 1.8 ms p50 (I, by GoModel's own vendor) | 112 MB, 9.7 ms (I) | Envoy: small, plus a control plane | Small | Sub-ms (V) |
| Maturity | 54k stars, weekly releases | Frequent releases, 1,182 open issues, young plugin API | Pre-1.0, 1.2k stars, one vendor | Mature, but the useful parts are hosted | Kubernetes-centred | Large, AGPL, aimed at resale | Archived: rule out |
| Migration effort for us | none | Large: lanes to Routing Rules (generated by model-plan), 9 callbacks to Go `.so`, spend-log readers, key minting in `room_keys.py`, Copilot proof | Large and riskier (pre-1.0, few hooks) | Large, features missing | Needs Kubernetes | Wrong shape (AGPL, resale panel) | Dead end |

Notes on the matrix:

- Bifrost's own docs say that when every provider fails, "the original error from the primary provider" is
  returned. That is the same "fallback re-raises the head's error" pain, so a move would not remove it.
- TensorZero is archived since June 2026 (GitHub API `archived: true`). Rule it out.
- Helicone's `ai-gateway` (636 stars, GPL-3.0, last push 2025-11-21) is stale. Portkey's useful governance is
  hosted. Envoy AI Gateway fits a Kubernetes mesh we do not run. new-api is an AGPL resale panel. These four
  were read for fit only and not studied further.
- Nothing newer and clearly better turned up. The two realistic candidates are Bifrost and GoModel; GoModel has
  the smallest footprint but is pre-1.0 with no plugin model today.

## 5. Recommendation: stay on LiteLLM, fix the named pains, and earn a Bifrost decision with a mirror

**Stay on LiteLLM now.** Reasons:

1. The rig's behaviour lives in nine callbacks (about 2,000 lines of Python) that read LiteLLM internals
   (`Router.acompletion`, `cooldown_cache`, `model_cost`, `async_filter_deployments`). Bifrost has a hook for
   each stage, but they are Go `.so` plugins built on the target host with an exact version match, and the rig
   has no Go toolchain or Go code. That is a rewrite, not a port.
2. Bifrost does not fix the two pains that cost the most rooms: chain behaviour (it also returns the primary's
   error, has no wait-for-earliest-return, and no per-model cooldown was found) and per-model rate pacing (its
   limits sit on virtual keys).
3. What Bifrost would fix is real but narrow: memory (about 0.2 GB against 0.85-4.5 GB), Prisma (no Prisma at
   all) and hot config. Two of those three can be reached without replacing the gateway: the restart outage by
   a front with process handover (Option A in the existing task), and runaway memory by the existing
   `MemoryMax` plus watch daemons.
4. The numbers that support a move are vendor or competitor benchmarks on a mock backend. The rig's bottleneck
   is upstream quota, not gateway overhead (about 31 ms p50 of LiteLLM against model calls of 2-30 s).

**Not a hybrid yet.** A Bifrost in front of LiteLLM adds a hop, splits key accounting in two places and keeps
every pain except the restart. Revisit only if the shadow numbers below say go.

**Keep the door open with evidence.** Run the measured A/B the owner already filed, but as a mirror, so it costs
no room anything. Go criteria for a later migration (all must hold): RSS flat under a 6 h replay of the real
traffic shape; tool-call pass-through equal on every provider the rig uses; Copilot device flow works; Routing
Rules reproduce a generated lane with its chain; a Go plugin reproduces `quota_gate` and `chain_deadline` in
under a week of work; spend-log readers adapted in under two days.

## 6. Plan, small and reversible steps

| Step | What | Reversible by | Gate to continue |
|---|---|---|---|
| 1 | A thin front on the gateway's public port (haproxy or nginx) with LiteLLM on a second local port. This closes the "restart refuses connections" task by handover (new process started and ready on the second port, front switched, old one drains with no new arrivals), and gives the one place where traffic can later be mirrored or split. Filed as `docs/TASKS/proposed/rig-host-2026-10-04-a-front-on-the-gateway-port-for-handover-and-later-mirroring.md`. | Point clients back at the LiteLLM port, remove the front. | A forced reload under a 0.5 s probe loop sees zero refused connections and zero 5xx. |
| 2 | Fix the cheap LiteLLM pains in place: upgrade path with `litellm-local-fixes` proven, memory watch tuned, `/v1/models` hiding a cooled lane, a failing upstream's own error text kept through the chain. | Each is a patch with a `.bak`. | One week with no OOM and no restart-caused 5xx. |
| 3 | Bifrost on a spare test slot (109/105, never 104, never a local run): config generated from the live `model_list` by a small converter, Postgres log store, keys minted by script. Provider smoke test: each live provider, tool call and stream, Copilot device flow. | Delete the slot. | Smoke test passes for every provider the rig uses, or the gaps are written down and weigh against a go. |
| 4 | Shadow: the front mirrors a sample (start 5%) of chat requests to Bifrost, fire and forget; the answer to the room always comes from LiteLLM. Compare status, latency, tool-call shape and RSS for 6 h, then 48 h. Mirrors cost provider quota, so cap them with `budget_gate` rules and exclude `last-chance` and `lead`. | Set the mirror to 0%. | The go criteria in section 5. |
| 5 | Only after a go and the owner's yes: canary split of 5%, 25%, 50% of one non-critical lane family (`bulk`, `fast`) to Bifrost, rooms unaware; the Go plugins for `quota_gate`, `chain_deadline` and `lane_wait` land before any lane that needs them. | Front weight for Bifrost back to 0. Both gateways keep their own key sets and logs until step 6, so nothing is lost. | A week at each stage with a room-failure rate no worse than baseline. |
| 6 | Cut over lane by lane, `last-chance` and `lead` last. Keep LiteLLM runnable for a month. | Front weight back to LiteLLM. | Owner sign-off, then retire LiteLLM and its Prisma watchers. |

The rollback for every step is the front's weights or the port it points at, because the front exists from
step 1. Steps 3 to 6 are not authorised by this document; each needs the owner.

## 7. Sources

- Bifrost: [repo](https://github.com/maximhq/bifrost), [setup and stores](https://docs.getbifrost.ai/quickstart/gateway/setting-up), [fallbacks](https://docs.getbifrost.ai/features/fallbacks), [Go plugins](https://docs.getbifrost.ai/enterprise/custom-plugins), [virtual keys](https://docs.getbifrost.ai/features/governance/virtual-keys), [routing rules](https://docs.getbifrost.ai/providers/routing-rules), [providers](https://docs.getbifrost.ai/providers/supported-providers/overview)
- GoModel: [site](https://gomodel.enterpilot.io), [repo](https://github.com/ENTERPILOT/GoModel)
- Benchmark by GoModel's vendor: [GoModel vs LiteLLM vs Portkey vs Bifrost, June 2026](https://enterpilot.io/blog/benchmarking-ai-gateways-gomodel-litellm-portkey-bifrost-june-2026/); Bifrost's own claims: [benchmarks page](https://www.getmaxim.ai/bifrost/resources/benchmarks)
- [Portkey gateway](https://github.com/Portkey-AI/gateway), [TensorZero](https://github.com/tensorzero/tensorzero) (archived), [Envoy AI Gateway](https://github.com/envoyproxy/ai-gateway), [new-api](https://github.com/QuantumNous/new-api), [Helicone ai-gateway](https://github.com/Helicone/ai-gateway)

Unverified and worth knowing: whether Bifrost's Go plugin API is open source or enterprise-only (the docs page is
under "enterprise"); Bifrost's GitHub Copilot device flow; whether GoModel can reload a file config without a
restart. Each is a step 3 item, not an assumption.
