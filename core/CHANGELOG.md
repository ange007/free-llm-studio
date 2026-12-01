# Changelog

Changes to the gateway, the policy and the tools. Dates are when the change was measured, not when it was
written. Anything without a number behind it does not belong here.

## Unreleased

## 0.1.0 (2026-12-01)

- The plugin's aggregate is guarded by a check that is not part of the set it validates. `agent-tools/opencode/fl-orchestrate/tests/suite-chain-check.js` runs as `pretest`, before the chain, and fails when a `tests/test-*.js` file is not invoked by `scripts.test`: CI's `js-plugin` job calls `npm test` and names no file, so a file outside the chain runs nowhere (that is what happened to `test-orchestration-boundaries.js` until 2026-11-29, `docs/test-audit-2026-11-29.md` finding 5.9). It runs before the chain on purpose - a segment cannot certify its own presence - and its name is outside the `test-*.js` glob, beside the suite's other helpers (`assessment-fixture.js`, `legacy-policy.js`). The chain is split on `&&` and parsed, never filtered: every segment, empty ones included, must be exactly `node tests/<file>`, each non-manual file is invoked exactly once, and `test-offline-smoke.js` is the only exemption and is named with its reason (it reads the host's own `opencode.jsonc`, so registering it would make `npm test` red on every machine without an installed configuration). Nothing else may be in the aggregate: `# && ` in front of the chain comments the whole line out in the shell (the runs happen none), `echo node tests/<file>` only prints the command, a piped segment reports `tee`'s exit code, and an empty spot is a broken join - each was measured 2026-11-30 as `npm test` rc=0 with a green chain before this parse. Measured through `npm test` itself, the chain as committed gives rc=0 (42 segments, 42 distinct files of 43 on disk, one exempt); removing the `test-orchestration-boundaries.js` segment, prefixing the chain with `# && `, appending `&& node tests/test-assessment.js` a second time, replacing the `test-package.js` invocation with `echo node tests/test-package.js`, joining an empty segment, and adding an unregistered `tests/test-brand-new.js` each give rc=1 in pretest, before the chain runs. The one thing `npm test` cannot enforce about the check itself is the `pretest` entry: with `scripts.pretest` removed, `npm test` is green and the check never runs.
- The plugin's JS suite is reproducible and CI-gated. `agent-tools/opencode/fl-orchestrate/package-lock.json` carries the `redis`/`@redis/*` subtree `@opencode/plugin` 2.3.0 pulls in, so `npm ci` reproduces the tree a fresh clone needs (measured: `npm ci --dry-run` on the committed lock exits 1 with six missing packages, rc=0 after the lock is regenerated; a clean `npm ci` then installs 345 packages in 8 s and `npm test` passes). `checks.yml` runs the plugin's suite as a job of its own (node 22, `npm ci` + `npm test`, the lock as the cache key), so a regression in the prebuilt JS package fails CI - the published artifact was previously covered by nothing. The aggregate runs the registered files (42 registered of 43 on disk at this commit, one manual check exempt and guarded by `tests/suite-chain-check.js`).
- The core can cut its own release tags. `lib/release.py` (semver, `release.toml`, tag verification; stdlib only, installed beside the other `lib/` helpers) and `tools/release`
  (`cut --candidate`, `withdraw`, `publish`, `describe`; maintainers only, not installed) refuse a cut on a dirty or suite-unproven tree, a failing `install.sh --dry-run`, an
  engine the previous tag cannot read, and a `release.toml` `contract` that is not the level `docs/contract.md` section 0 states. Measured by `tests/release-lib.py` (14 checks) and
  `tests/release-cut.py` (38 checks, throwaway repositories and a generated signing key). No tag is cut by this change.
- `docs/contract.md` opens with `## 0. The contract level`: level 1 and the table of every file in it (`usage.json` 2, `guard.json` 1, `health.json` 2, `model-watch` report 2).
  `tests/contract-level.py` reads each producer's own constant and fails when one differs from the table. Sections 2 and 3 now say what the producers write: `lane_on`,
  `auto_routed`, `failures[].message`, `lanes`, `cooldowns`, `served`, and guard.json's `agent_lanes_ok`, `dead_lanes`, `gateway_down`.
- `release.toml` gained `product`, `version = "0.0.0"`, `contract = 1`, `engine` and `side_effects`; `[third_party.litellm]`, which `install.sh` and `lib/pins.py` read, is unchanged.

## 2026-11-22 — a call records the time it waited in the gateway's own gates, and that time is not the provider's

`chain_deadline.note_wait` stamps `rig_wait` ({gate: seconds}) and `rig_wait_s` on the request's spend-log row: `meter`, the counter slot quota_gate's filter waits for (up to
`key_wait`, an agent 10 s), and `lane`, lane_wait's sleep before it walks a lane again (a quota hold's wait included). The filter runs after the attempt's `rig_link_start` was
stamped, so its wait also moves that stamp and the attempt's own clock past it: a link's seconds, its first-token seconds and a failed link's seconds are the provider's alone, and
the planner no longer charges our queueing to a deployment. A counter wait of 1 s or more says one journal line; model-reliability's per-deployment `_latency` has `wait` {n, p50,
p95, max} beside the provider's own seconds (`latency_plan.WAIT_SECONDS`, one expression). Measured on one gateway: a model asked directly answered its first token in 0.6-0.8 s, the
same model in rooms over 72 h at p50 10.2-11.1 s whatever the prompt size, and nothing told the two apart. Test: `tests/wait-is-recorded.py`.

## 2026-11-21 — a file a release moves or removes is retired from the hosts that had it

`install/retired.tsv` (path, reason; `{prefix}/bin`, `{etc}`, `{lib}`, `{systemd}` as in the manifest) lists installed paths a release stopped installing. Each `install.sh` run copies a listed path
that exists to `/var/backups/free-llm-retired/<date>/` (the path mirrored) and removes it; it acts on exact listed paths only, refuses a path outside the manifest's roots, a `..`, a glob or a
directory, and `--dry-run` / `--retire-only` report or run just that step. Measured: `budget_gate.py`, `prune_guard.py`, `rating_match.py` and `tool_probe.py` moved from `lib/` to `litellm/`
and the old copies stayed in `/usr/local/lib/free-llm/` until removed by hand; the four are the first rows. Test: `tests/install-retired.sh`.

## 2026-11-20 — a boxed head that is cut on a large share of its calls just now is failing

`latency_plan.cut_hot` (policy `head_failing.cut_share`, `cut_minutes`, `cut_min_calls`; defaults 0.25 of the calls over 30 minutes, 8 calls; 0 turns it off): the box's own cuts
(`rig_box_cuts`, read by `stats_rows(cuts=)`) are still no failure of the share or timeout legs, but a head cut on more than a quarter of its last half hour of calls gets the failing
mark, which the gateway holds out of the lane and a replan reads. Measured on one gateway: a boxed head went from 0 cuts an hour to 29 of about 70 calls in the hour, every 1-token
probe on the lane took 51 s for two hours, and the lane read ok because each cut call was answered by the next link. Test: `tests/head-box-cut-share.py`.

## 2026-11-20 — a stall rule for a stream that never starts its answer: log-only

`stream_stall.py` (pure: `decide`, `settings`) and `stream_deadline.py` record, per streamed call, whether a stall rule would have cut it (`stream_would_cut`,
`stream_would_cut_s`, `stream_stall_mode` on `spend_logs_metadata`, a counter) - first answer later than 150 s, or no chunk at all for 45 s (a stream that has
streamed steadily) / 120 s (one that has already waited over 10 s for a chunk, or has sent none yet). Mode `log` by default; `apply` (cut a stream that has a
fallback) exists and is off; `off` stops it. Measured on 5,080 streamed calls in 4 days: the 70 that never answered streamed reasoning chunks to the end (gaps
1-6 s), so a gap rule alone catches none and would kill a quiet-then-answering class (85 of 846 calls over 45 s). Settings `STREAM_STALL_*` in `hooks.env`
(docs/policy.md). Test: `tests/stream-stall-rule.py`.

## 2026-11-20 — LiteLLM pin 1.99.0 -> 1.100.4 (GHSA-7hp6-4w63-5g45)

GHSA-7hp6-4w63-5g45 / CVE-2026-114612 (High, CVSS 7.7): an `internal_user` can mint a forged `proxy_admin` token and
reach code execution through the MCP stdio endpoint; 1.99.0 is affected, 1.100.4 is the lowest fixed release (the
1.99.x line has no fix). `release.toml` pins `litellm[proxy]==1.100.4`, the lock is regenerated from the upgraded
gateway (`rig-update litellm --freeze-lock`, 134 packages; uvicorn 0.52.4 -> 0.54.0, fastapi 0.141.1 -> 0.165.0) and
the migrations head is `20260829000000_add_model_access_group_budget_table` (four additive migrations: two new tables,
new columns with defaults). Upgraded on the reference gateway 2026-11-20 00:45 by `rig-update litellm 1.100.4
--post-install litellm-local-fixes` (both local fixes still needed and re-applied), verified: 194 models, `code` and
`review` 200, a streamed `code` call complete, the assessment door 200, 13 hooks loaded and no patch FAILED, 0 5xx
and 0 tracebacks in the first 6 minutes.

`task_analysis` now records itself in `/run/litellm/hooks.json` like every other callback. It was absent there
(while answering 200), and rig-update's verify failed the first upgrade attempt, and its rollback, on "callback
task_analysis is configured and did not load".

## 2026-11-16 — the task-analysis door: what a task IS and how it should be executed

A stateless decision engine behind the alias `task-analysis` (planner-written, pointing at `fast`, so a
host without the callback degrades to a cheap completion, never a refusal). It scores five independent
characteristics 1–5 (complexity, risk, scope, uncertainty, verifiability), decides decomposition, and
returns a versioned document (`schema_version` 1.1): the strategy, the stages with the lane each wants,
findings (each `observed` / `inferred` / `unknown` — absence of data is an `unknown`, never a claim about
the project), `missing_information` questions, and the premium checkpoints. One implementation, three
doors: the HTTP door (model name `task-analysis`), the `task-analysis` CLI, and the consumer's `analyze_task`
MCP tool over the same document. `heuristic` (deterministic, zero model calls), `llm` (one bounded call of a
configured small model, strict JSON, validated field by field), `auto` (the default: heuristic first, the
classifier only when the reading needs interpretation — short-without-metadata counts).

Measured 2026-11-16 on the reference gateway, `fast` lane, live proxy: the 9-task classifier benchmark
(`tests/task-analysis-bench.py`) — `fast` 2.9 s mean, type agreement 0.89, score closeness 0.67, 0 fallbacks;
`plan` 12.5 s, 1.00 / 0.67; `strong` 11.0 s, 1.00 / 0.75 but 5 of 9 calls fell back (unstable); `code`
14.1 s, 1.00. The live door answers the architecture reference task in 1.2–1.7 s through the classifier
(decomposition `required`, strategy `research_synthesis`, premium checkpoint on `synthesis` only); the
Ukrainian-titled panel tasks read by the classifier carry the right signals (`localization`, `queue`,
`hold reasons`). `tests/task-analysis-engine.py`: 24 scenarios, 131 assertions, offline, all green; the
door, the CLI and the planner rows verified against a throwaway proxy on the gateway.

* `litellm/task_analysis.py` (module → `/etc/litellm`): the engine — `analyze()`, the heuristic, the
  classifier call (bounded input/output tokens, timeout, one retry for the codes a wait fixes), the merge
  rules, the Policy Engine, `derive_findings`, the recursion tripwire, the alias door.
* `litellm/task-analysis` (tool → `/usr/local/bin`): the CLI; exit 0 / 1 (refused) / 2 (usage).
* `modelplan`: the planner writes the alias into `router_settings.model_group_alias` (before
  `alias_fallbacks`, so the door gets `fast`'s chain like every client alias) and lists
  `task_analysis.handler` in the callbacks; the alias is written only when `fast` is in the plan and never
  shadows a real group named `task-analysis`. No lane's head, measurement or rating changes.
* `install/manifest.tsv` rows (module, tool), `install/hooks.env.example` the `TASK_ANALYSIS_*` keys.
* Docs: [docs/task-analysis.md](docs/task-analysis.md) (Ukrainian), contract section 1b.
* Benchmark: `local-probes/task-analysis-bench.py` + `local-probes/task-analysis-bench-lanes.py` (explicit, needs the network; not installed, run on the gateway host).

## 2026-11-11 — lane pools, the written lane order, the paid switch and a ceiling's reset have one owner each

Measured 2026-11-10/11 on the reference gateway: the live policy holds `lanes:` and no `paid:` block, so the tools that read the raw block
(`model-catalog`, `model-advise`, `policy-drift`, `provider-audit`, `model-daily-cap`, `provider-discover`, `provider-apply`'s lead order, `model-setup`)
saw no paid account at all, while the planner (which normalises the policy) saw four; usage.json `lead.queue` listed the policy's first lead provider while
the written `lead` head was another model; the rig kept seven lists of lane names of its own.

* `lane_policy.paid_accounts(pol)` / `paid_switches(pol)`: the one reading of the owner's paid switch, `lanes:` included; every core reader calls it (the
  block's two writers excepted). A reading is kept per policy text (1.2 ms a reading of the live `lanes:`, about 90 us kept).
* `lane_roles.POOLS` / `pools()`: what a lane is for (`work`, `start`, `escalation`, `resolver`, `presiding`, `review`, `static_review`, `paid_rung`,
  `last_resort`, and from the role fields `agent_review`, `loop`, `client`, `paid`, `paid_by_design`), published in guard.json `lane_roles.pools` with each
  lane's `paid`, `paid_by_design`, `steps`, `few_calls` and `pools`. `lead` is `paid: any` (its marked providers' priced rows lead it, as they did).
* guard.json `lane_order` (`model-plan`, after each config write): each lane's links as written, head first; usage.json `lead.queue` and
  `last_chance.queue` list the providers in that order (`place`), then a marked provider with nothing written.
* providers-state.json `providers.<id>.money_ceiling`: `{usd, resets_at, reset_label, day_zone}`, the end of the provider's own day (`day_window`).
* Latency and cache share read the store key alone (one run of each writer keyed every proven row: latency 39 of 39); outcomes keep the route cell, whose
  30-day window still holds 83 `code` rooms of one route against 2 under its store key.
* Tests: `tests/lane-pools-published.py` (with the ratchets: 12 literal lane pools left in core modules, may only fall; no raw `paid:` reader),
  `tests/store-keys-identity.py`.

## 2026-11-10 — the catalogue says who each row is and what it costs

A reader with no gateway module (the rig's panel host: `identity` needs the rating matcher, which reads the gateway's stores) kept its own copy of the
model-name rules (`modelident`), and its price rule of the account's state (`settled_free`). Measured 2026-11-10 on the reference gateway: the panel's
key and the core's `model_key` differed on 185 of 2668 catalogue rows (a snapshot, a `:tag`, a size read as a precision), and its price rule on the
subscription's 0x models and the flag-beside-a-price rows the planner already settles by `identity.price_class`.

* `litellm/catalogue_stamp.py` writes two keys beside every catalogue row: `identity` (`product`, `line`, `family` from `identity.model_key`, and `name`,
  `rating_match.display_name`: no vendor directory, `:tag` or `-free`) and `price_class` (`class`, `source` from `modelplan.quota.row_class`, the learned
  kinds and the owner's free accounts read). A row nothing can judge is stamped `unknown`. `model-catalog` stamps all it writes, `provider-discover`
  stamps in `carry_over` (all three of its writes), so a row either adds is stamped by the other's next pass.
* The family is the key rows of different providers are one model by; the product is one deployment.

## 2026-11-10 — one policy loop: the policy writers are stages of `model-policy`, one write and one plan per pass

Measured 2026-11-07..10 on the reference gateway: ten timers ran the eight tools that write `providers.yaml` or ask the planner (quota-watch and
quota-replan every 5 min, model-refusals and last-chance-scrub every 10, model-daily-cap every 30, model-guard every 45 with a nightly sweep,
model-repair every 2 h, litellm-unpin and model-deny-recheck nightly), each with its own write, its own `model-plan --apply --write` and its own
proxy restart, in whatever order the clocks fell. The deciders ran 1-4 s at the median (192 s at most, their planner run included).

* `model-policy` (one timer, every 5 min) runs them as stages of one process, in a fixed order, each with the cadence, arguments, environment file
  and a time budget of its old unit: first the deciders (quota-watch, quota-replan, model-daily-cap - with `--recheck` at 03:50 -, model-refusals,
  litellm-unpin, last-chance-scrub), then the measurers (model-guard - the full sweep at 04:55 -, model-repair). Each stage is the tool's own `main()`,
  in a thread, one at a time; a stage that raises or outruns its budget fails alone and the pass exits 1.
* While it runs, `gateway_store` holds its door open (`open_door`): a stage's `update_policy` / `write_policy` is checked against the policy as the
  earlier stages leave it (a change another stage already kept answers "nothing to change") and kept; its `request_plan` waits. When every decider
  has ended or waits: ONE write of the policy (each kept change applied again, in stage order, to the file as it is under the plan lock) and ONE
  planner run for all the requests (`merge_plan_asks`: the lanes of all, every urgent head, an urgent restart when any reason was urgent). Every
  waiting stage gets that run's real result - quota-replan still keeps a provider waiting when the planner fails. A measurer's repair is a planner
  run of its own, because it measures the lanes after it.
* The ten timers are deleted; the tools' services stay (`enable no`) for a run by hand, and a tool run by hand, from the panel or `systemd-run`
  writes and plans by itself as before. `model-policy --status` says when each stage last ran; the record is `policy-loop.json`.
* model-repair stays a stage, not retired: in the same five days it re-planned four lanes whose head answered prose to a tool call, while
  model-guard skipped most of its passes on its budget gate and rated that same head fit.

## 2026-11-10 — one source, part two: the price class decides "free", stores key a deployment, listings are registry data

Owner decision 2026-11-10: a connected subscription's 0x models (the catalogue's free flag on a subscription account) are `included`, at the tail
of the lanes, and a model flagged free whose listed price is above zero is priced.

* "Is this row free" is `identity.price_class` and nothing else. `last_chance.row_is_free` / `entry_is_free` read it (a deployment: the class the
  planner stamped, `model_info.price_class`, after the facts any reader has); the old free-route-or-zero-cost guess is gone. The quota gate's
  spent hold (`holds_row`, `provider_spent`) reads the same class through `provider_map.entry_price_class` / `row_price_class`; `marker_free`,
  `price_free` and `provider_map.free_marked` are deleted. The planner's `settled_free`, `free_class` and `holds_model` read it too
  (`modelplan.quota.class_of` / `row_class`), and so does `measured_rating` (`listing_class`: a listed model is free, or draws on its
  subscription's purse, by its class; `listed_free` and `included_ids` are gone). Measured before on the reference gateway (`identity-shadow
  --section 2`, 3 days): row_is_free differed on 55 of 2669 catalogue rows, entry_is_free on 18 of 188 deployments, the gate's `:free` rule on 31,
  measured_rating's purse rule on 29; after (the new code run read-only on the same gateway): 0 on every reader (the shadow now holds each reader
  against the part of the answer it reads).
* `price_class` gained: a free band's tag at any account (`Registry.free_tags`, `tag`), the planner's stamp on a written deployment (`stamped`),
  a stated price above zero outranking a free flag, the flag deciding where nothing is stated (`flag`), and the source `zero_rated` - an included
  row its subscription rates at nothing (the 0x model; a stated zero; `model_info.free` on a deployment). `identity.costs_nothing(class, source)`
  (free, or included at nothing) is what the lanes' free/paid key and a spent window's scope read, so a 0x model keeps the place its account's
  free setting gives it; `row_is_free` says no for it, so the last-chance lane puts it behind the free tail.
* Stores and the planner's live chain key a deployment, not a route string two providers share (design C7/C10): `identity.store_key`
  (`<store name>|<deployment key>`, `provider_map.store_key`, `limits.row_key`). `ordering._read_live_lanes`, `previous_position`, `member_rows`,
  `live_since`, the hold of `stability.hold_members` / `marked.hold_marked` (`ordering.key_of`: a record set by route still matches) and
  `plan_gate.stamp_since` read it. The latency rows `model-reliability` writes, the cache-share rows `model-usage-json` writes and the rig's outcome
  rows are filed under it; the planner reads the store key first and the legacy route while a store still holds it (`limits.store_keys`,
  `stored`, `stored_sum`: outcome cells are summed, their sign worked out on the sum). An address no entry proves keeps the route (no guess).
* A provider's model listing is registry data (`adapter.listing`; `adapter.catalog` for a plan priced from its own listing): where, with which
  key (`bearer`, `query`, `none`), how the payload reads (`root`, `id`, `strip`, `context`, `methods`, `prices: false` where the printed prices
  are not the account's - groq's listing prints its paid tier). `listing_price.listed_items` is the one reader; `model-catalog` lost its five
  hand parsers (nim, openrouter, google, mistral, groq), `model-audit` its parsers and prefix ladder, `provider-discover` reads the same items.
  `tests/registry-listing.py` holds the recorded payloads (`tests/fixtures/listings`, 2026-11-10) to what the deleted parsers made of them: row
  for row equal.
* Ratchets: `tests/spend-row-identity.py` fails on a deleted free rule coming back and on a new reader of a row's free flag (a per-file count that
  only falls), and the free-literal allowance shrinks with the code; `tests/store-keys-identity.py` fails on a planner reader that looks a store up
  by the legacy route alone.
* Fixed while there: `lane_wait`'s `LANE_RETRY_AFTER_MAX` lets an empty value fall to the default; `day-boundary-scan` lists `plan_replay`'s day
  label; `bench-key` and `room-start-planner` read Hetzner's moved endpoint and the default room-start mode (`thompson` since S6).

## 2026-11-10 — which provider, which band: decided in one place

Owner order 2026-11-10: every "decided in more than one place" spot of provider and model identity goes. What tools decided by themselves is now the
identity layer's (`lib/identity.py`, read through `provider_map`) or registry data with one reader:

* Spend readers name the provider with `identity.of_spend` and the endpoints the answered rows prove (`known_endpoints`; a failed row's own address is
  the last link's): `model-usage-json` (allowances, last-chance and lead sections; an endpoint nobody maps is `unknown`, never the SDK's name),
  `provider-state` (its spend groups select `identity.SPEND_SELECT` with the real deployment id; the config-route table and its head fallback are
  gone: `identity.of_route`), `model-daily-cap` (the day's rows, tokens and requests per provider, the owner's cap and a deny's scope; the
  exact-base reading kept "until C6" is gone, so is `deployment_basket(exact=)`), `policy-drift`, `budget_gate`, `llm-stats` (the 429 share is per
  account and model, no longer per route prefix).
* No tool guesses a provider from a model prefix: the quota gate's events name theirs from the deployment's address and route (`_event_provider`),
  its pools strip the provider's prefix once (`identity.upstream_id`), `model-watch` files a verdict under the provider the endpoint proves (the
  name the planner's `stored_probe` reads; a verdict nobody is sure of is not filed). The generic-prefix constant is gone: `provider_map` takes
  its tables from `identity.Registry` (`endpoint.generic_prefixes`).
* A free band is registry data: the `free_tier` of an account with a `free_only` meter (`provider_map.in_free_band`; OpenRouter's `*:free`, plus
  `free` for its router id), its tag (`provider_map.free_tags`, `without_free_tag`) and the words of its spent 429 (`spent_words`, now also
  `openrouter_free_tier_daily`; `model-repair` reads them). `last_chance.row_is_free` / `entry_is_free`, `quota_gate.provider_of` /
  `provider_spent`, `modelplan.quota` and `local_window` ask it; nothing in code tests a `:free` suffix. Behaviour is unchanged: the switch of
  `row_is_free` / `entry_is_free` to `identity.price_class` waits for the owner's decision on two classes the shadow showed differ (a connected
  subscription's catalogue rows - free by their flag, included by price class; and a model flagged free whose listed price is not zero).
* Paid is one rule beside the price class: `identity.paid_row` (was `lane_policy.paid_row`). It was put in `lane_policy` because a test of a
  checkout on a host with the gateway installed imported the installed, older `identity`: `model-plan` puts the installed library in front, and
  `gateway_store` put it first while looking for `filestore`. A checkout's own `lib/` now comes first (`provider_map`, `gateway_store`).
* Provider quirks are adapter data: Mistral's `prompt_cache_key` and empty-turn repair are `adapter.body`, the nemotron preamble switch is the
  registry's `model_quirks` (`strip_thinking` names no provider or family; two dead lane names left `AGENT_TIERS`); the sign-in of a connected
  account is `adapter.signin` (`provider-apply`, `provider-state`); a direct call's endpoint and key are `provider_map.chat_endpoints`
  (`adapter.openai_base` for a native or local provider; `model-probe`, `model-score`, `nim-triage`, `model-setup` lose their hand tables).
* Ratchet: `tests/spend-row-identity.py` fails on a new route-head split, a generic-prefix constant or a free-band literal outside the identity
  layer. Tests: `tests/registry-data-one-reader.py`, `tests/strip-thinking-reasoning-family.py` (a body rule moves with its adapter object).

## 2026-11-10 — a free model on a paid account is a free row

Measured 2026-11-09 on the reference gateway: 30 calls and 759,920 prompt tokens to three free models of a subscription account moved none of the
account's windows (rolling 2.0 / weekly 3.0 / monthly 96.0 before and after), yet the planner treated every row of a paid account as paid - behind the
free rows of a `paid: tail` lane, outside every `paid: no` lane. Paid is now a property of the ROW (`lane_policy.paid_row`): the account is one of `paid:` AND
the row's price class (`identity.price_class`, a stated zero or the vendor's free marker) is above free; an included, priced or unknown row stays paid. Every
place that asked "is this row paid" asks it: `quota.row_paid` for a planned candidate (the chain's order, the head and lead rules, widening, auditions,
`lane_pool`, the favour pass, the marked lanes), `limits.chain_rank` for a written deployment (`paid_to_the_tail`, `paid_fallback_violations`, `--dry-run`).
The favour-only exemption of `chain_rank` is gone: it is the general rule. A favoured row now leads by the owner's word in `paid_to_the_tail` as well
(`leading_deployments`): measured 2026-11-10, a favoured model placed second in five `paid: tail` lanes stood fifth in the config because the vercel copy of the
head (a free row of a paid account, so "paid") became the first paid row and the free rows that may lead were pulled in front of it.

A 429 or refusal that names a balance or an allowance on a free row of a paid account holds that row (key and model) and learns its limits there
(`plan_limits`); the account's priced rows stay in the lists (`quota_gate.free_row_event`). `learn_429` no longer names a provider: the words of a spent free
day band are the `spent_words` of the account's free-only quota meter in the registry.

* Tests: `tests/free-row-on-a-paid-account.py`; `tests/owner-favour.py` follows the rule.

## 2026-11-09 — the owner can favour a deployment for some days

A free model no leaderboard rates yet can enter a lane only through our own measured-rating auditions (a few models an hour, never the head), though
the owner sometimes sees one do very well. `model-favour set <provider:model> --lanes all --days 1 --why "..."` stores a favour in the new
`favours` store (`{name, lanes, rank, until, by, why, set_at}`, `favours.py`); `model-plan` puts the live favours' deployments at the head of their lanes
(`modelplan.favour`, the pass after the auditions), in `rank` order then the time they were set, ahead of every rated model - when each passes the
lane's hard checks (key, deny list, tool calls, context window, request cap, a free price class). One that fails a check is reported in the plan and
not placed; the rating floor is the only check a favour overrides. The same deployment set twice is one favour; an ended one is ignored and dropped
by the next write. The plan says which lane carries a favour, until when and why, and writes `model_info.favour` on the row; a favoured live head is
no incumbent, so no head tenure keeps it in front after the favour has ended. `list` and `remove` complete the tool.

* Tests: `tests/owner-favour.py`.

## 2026-11-09 — a link marked failing is a request's last resort; a used month and a runtime with no memory leave the lanes

Measured 2026-11-09 on the reference gateway: a reviewer's request asked for a reader rated 71+, which left two groups of `review` (one model paced
to 20 calls a day, one marked failing). `failing_filter` held the mark out because the lane's unrated links were usable - not for this request - so
355 requests in 3.5 h ended in a `LaneHeldOut` after about 5 s each, with no call sent, naming the return of a link the reader could not use
(00:00 UTC, the free band of another account). A trial key answered 0 of its calls in 7 days ("limited to 1000 API calls / month", raised as a
500), and a local model its runtime had no memory to load failed 49 of 49; both stayed lane links.

* `failing_filter` counts the marked links it holds out on the request's `rig_chain` (`failing_skipped`); a walk none of whose attempts could
  be answered by another try is walked once more at once with them let in (`quota_gate.open_failing`, `failing_open`), streams included.
* `lane_wait`: the return a gateway 429 names is one of the request's own links (a reader's `rig_reader_keep`); `Retry-After` is capped at
  `LANE_RETRY_AFTER_MAX` (300 s).
* `chain_deadline`: a retry of a group the gate held out whole is not slept before (the ~5 s of every refused request).
* `quota_gate.spent_month`: a refusal whose words say a monthly allowance is used, whatever its status, is a spent allowance until the 1st
  (UTC): `quota_402` from the account check's record (`provider-state` keeps those words), and at once from a call (`learn_balance`).
* `plan_limits.memory_refusal`: a runtime that says it has no memory to load the model refuses that model for `MEMORY_HOLD` (30 min), a
  keyless runtime included; the gateway holds it out of every lane and the planner's store refuses it for as long.
* Tests: `tests/held-lane-last-resort.py`, `tests/spent-month-and-memory.py`.
* Measured live after the first ship: the trial key's failure event named only its endpoint and LiteLLM's provider word (no basket), and
  `provider-state` kept a sample only for a 402. `learn_balance` reads the basket from the deployment's route (`_route_basket`) and `tally`
  keeps the words of a used month as the error text.

## 2026-11-09 - a spend row's provider is `identity`'s answer, in every reader

Measured 2026-11-09 on the reference gateway (7 days, 5845 failed calls): `model-reliability` filed 3604 failures under a provider `?` and
failed calls of three providers' models under a fourth. The first are requests that exhausted a lane (no deployment; RouterRateLimitError 1525,
LaneHeldOut 718, Timeout 402, ...), logged under the lane's name with no endpoint. The second: a failed call's row carries the LAST link's
`api_base`, provider field and `model_id` beside the `model` of the link that failed (12% of the week's failed routes had an `api_base` other than the
one their `model_id` answered at).

* `identity.spend_lane(row)` names the lane a failed row is about, `identity.of_spend` says `Who.lane` for one that reached nothing, and reads a
  failed row route first, then the endpoint its `model_id` is known at (`known_endpoints`), then the router's deployment, and its own fields last.
  `identity.spend_account` is the account a report files a row under. `identity.SPEND_SELECT` / `SPEND_GROUP` are the columns a reader selects, and
  `identity.PROVIDER_FIELD` the one place that names the provider column.
* `model-reliability` prints its provider table and writes the flat means and per-day buckets from one `spend_window` read through `identity`: no
  provider `?`, a section of lane failures by lane and error class (also `_lane_failures` in the store), and the failed calls nothing proves a provider
  for. Its daily provider buckets are by account, no longer by the route's prefix (`openai` was twenty providers).
* `model-usage-json`, `model-health`, `llm-stats`, `provider-state`, `identity-shadow`, `quota_gate`, `stream_deadline` ask `identity` too;
  `model-health` lost its own `attribute` / `baskets` rule, and a lane's gateway-made failure is no route's health.
* `tests/spend-row-identity.py` holds it, with a ratchet: no file but `lib/identity.py` names the provider column.

## 2026-11-05 (f) — a credit allowance's day may go a burst at once

Measured 2026-11-05 on the reference gateway: a free credit allowance (246 magicubes a day) was read at 17:45 UTC with 4 spent and held `today's
pace: 4 of 246 magicubes used` until 17:49 UTC. The credits pace allowed `day * elapsed / period + cheapest call` = 3.2; the call counter lets a
model's day go `day_pace.burst` (0.1) at once, which this window never had.

* `quota-watch` `read_credits`: the allowance is `day * (burst + elapsed / period) + cheapest call`, the burst the policy's `day_pace.burst`
  (`pool_limits.day_pace`, default 0.1), the hold's end moved by the same figure. 4 of 246 is no hold; 30 of 246 is, until the elapsed share catches up.
* Percent and counted windows (`pace_day`) are unchanged: their day budget is fixed at the day's start and has no elapsed share.

## 2026-11-05 (e) — `model-daily-cap` counts routes, never a lane's name

Measured 2026-11-05 on the reference gateway: the day's 612 failures logged under `strong` (560 one account's 402, 52 the gateway's own "No
deployments available") read as one model with no answers, and the refusal-storm rule wrote `deny: strong: "daily limit (2026-11-05), spent
202 of 202"` into the policy.

* `outcomes_today` (the refusal storm and the owner's paid cap) counts only rows that name a deployment route and were sent to a provider
  (`provider_map.spend_route`, `spend_upstream`).
* A daily limit already written on a lane's name (a name the proxy serves that is no catalogue model) is dropped on the next pass, with one
  re-plan. Test: `tests/daily-cap-counts-routes.py`.

## 2026-11-05 (d) — `provider-state` judges an account by its last hour and counts a call where it was spent

Measured 2026-11-05 on the reference gateway: an account answered about 390 calls until 08:21 UTC, then only 402 "API budget exhausted"; its
row stayed `working` all day (failing needed ALL of the day's calls to fail), and its 560 failures were not even its own - LiteLLM logs a call
the router failed under the lane's name, which read as whichever provider the config listed last for that lane.

* `failing` also when every call of the last hour failed (`recent_failure`: at least 3, or one 402 whose words say the budget is spent -
  `quota_gate.spent_budget`, the reading that holds the account at the gateway); the row then carries that hour's error and 402 words, which
  `quota_gate.quota_402` and the planner's pause read. A day with no call in the last hour is judged by the day, as before.
* A spend row logged under a lane's name counts against the provider its address names (`provider_map.spend_route`, `basket_of_spend`); a row
  the gateway answered itself (no deployment, no address: `provider_map.spend_upstream`) counts against nobody. Test:
  `tests/provider-recent-failure.py`.

## 2026-11-05 (c) — a walk nothing could answer differently is not walked again for nothing

Measured 2026-11-05 on the reference gateway: one account answered every model 402 "API budget exhausted" in 0.2 s while the other links of a
lane were held; each walk was that 402 and "No deployments available", and `lane_wait` walked it again 4-7 times (44-97 attempts) until the
client hung up at 60-270 s - about 350 room calls.

* `chain_deadline` sorts every failed attempt (`live_attempts`): dead when quota_gate's filter left its group nothing (`quota_gate.held_out`
  marks the request's `rig_chain` record) or the provider refused it outright (a 4xx other than 408/429, a 402 whose words say the budget is
  spent); live otherwise (a 429, a 5xx, a timeout, a group the router itself had nothing for - a link at its `rpm`).
* `lane_wait`: a walk with no live attempt waits only for a hold that ends within the caller's `key_wait` (an agent 10 s), else ends at once
  with one `LaneHeldOut` 429 that names the lane, the earliest known return and the provider's last answer. A walk whose every link has a
  known return waits as before; the backoff for a router's own `rpm` ceiling is unchanged. Test: `tests/held-out-walk.py`.

## 2026-11-05 — the planner's latency evidence is one read of the day

Measured 2026-11-05 on the reference gateway (EXPLAIN ANALYZE, one run of `--adapt`): its three statements over the spend log (the failing mark's
rows, the 24 h medians, the per-lane p90s) took 1,527 ms in the database and 1.4-1.8 s end to end; one `spend_window` read of the same day takes
564 ms and 0.7-1.0 s with the counting.

* `latency_plan.load_stats` reads the last day once through `spend_window` (`LOG_COLUMNS`) and counts it in Python (`stats_rows`): the same
  rules as the statements (a link's own seconds, an empty answer, a client that hung up, the gateway's own cuts, the stamped failed links),
  `percentile_cont` as linear interpolation. Its stats equal the statements' to the last float as of five recorded instants
  (`tests/latency-plan-window.py --live`, which keeps the three statements as the reference). `load_stats(now, window, read)` no longer takes a
  URL or a runner; `RECENT_SQL`, `MEDIAN_SQL`, `LANE_SQL`, `database_url` and `_psql` are gone.
* The rules of one call that `model-health` also counts (`->>` text, own cut, link seconds, held link) are `latency_plan`'s now: one reading.

## 2026-11-05 (b) — a provider's second account is its whole credential set

Until now an extra account was `<KEY>_<n>` alone and every other setting was the first account's: a provider whose address carries its account
id (`env_derived`, `api_base: os.environ/...`; one in the registry today, with two `env` names) sent a second account's key to the first
account's URL.

* **The names** (`key_slots`): account `n` is every `env` name of the entry and every name it derives, each with `_n` (`credential_set`); it
  counts only when every `env` name of it is set (`slot_complete`, `keys_held`), and none counts while the first does not.
* **The config door** (`key_twins`): account `n`'s row reads every `os.environ/NAME` of the first account's row as `NAME_n` (its key and its
  base), and is written only when all of them are set; `twin_rows` reads its base back in the first account's spelling. `identity` reads an
  `os.environ/NAME_n` base as the provider of `NAME`, so the row is the same provider and the same model.
* **The gateway** (`quota_gate.one_key_each`): two accounts of one route stay one choice though their resolved addresses differ
  (`key_slots.first_value`).
* **The panel's door** (`provider-apply`): `add_account` (`secrets` as ciphertext, `plain` in clear, named as the first account's settings)
  lands whole in the first slot that holds nothing, refused unless it carries every `env` setting or when it repeats an account held; `add_key`
  is an account of the key alone. Its base is derived from its own id before its rows are written, and its live check asks at its own address
  with its own key. `remove_key` moves the later accounts down whole; `remove` forgets every name of every account. `provider-state` names an
  account's settings in its slot (`settings`, names only) when there are several.
* With one key nothing changes a byte (`tests/provider-credential-sets.py`, `tests/provider-several-keys.py`).

## 2026-11-05 — a provider can hold several keys

Measured 2026-11-03: a free provider documents its limits per API key (10 requests, 4M input / 100k output tokens a minute); its one key served
nine lanes and the gateway's counter held it 16 times in 24 h at the 10-a-minute line, while every reader of a provider's key took only the first
name of its `env` list. A second key doubles what such a provider may be sent.

* **The names** (`lib/key_slots.py`, new): a provider's key is its first `env` name, as before; its other keys are that name with `_2` .. `_9`,
  each set in `.env` or not, and none counts while the first is not set. Two keys of one model are ONE model for ratings, outcomes and every rule
  of `identity.deployment_key` (it has no key in it), and two deployments for limits.
* **The config door** (`gateway_store.key_twins`, in `write_config` for every writer and in the planner's proposal): a row per key `.env`
  holds, the copy right behind its first key's row (same group and params, another `api_key`), made again on every write and gone with its key;
  `lane_chain` leaves the copies out, so chains, standbys and order read as with one key. The planner still plans one row per (key, model) under
  the first key (S2, `limits.deployment_id`).
* **The gateway**: each key is its own pool by NAME, counted and held at its own limit; a group's key twins are one choice in the filter, taken by
  the key that started the fewest calls in the last minute (`quota_gate.one_key_each`), so the place is still reserved; a request that tried a
  model under one key may try it under another in another group of its chain, never under the same (`once_per_request`, the attempt's key name
  on `rig_failed_links` for a second key only). A second key is paced and throttled by its first key's learned rows until its own 429s say
  otherwise (`pool_limits.keys_of`).
* **Key health**: a row per key (`key_health.row_id`: the basket for the first key, `basket|NAME` for another), so a key that answers never ends
  the episode of one that is refused; `provider-state` judges the provider by its first key, lists the keys of a provider that holds more than
  one (`keys` on its row) and tells the owner once about another key that is refused.
* **The panel's door** (`provider-apply`): `add_key` (ciphertext) lands in the first free slot, the same key twice is refused; `remove_key`
  with `slot` takes one out and moves the later ones down; either writes the rows at once and restarts the gateway for its `.env`; `remove`
  takes every slot. The planner reads a model's learned facts and price kinds under any key of its provider, the first first.
* With one key nothing changes a byte (`tests/provider-several-keys.py`).

## 2026-11-04 (f) — a request that asks for a reader at a bar is answered by one: no route of the author's model, none under the bar

Measured on one rig's review loop (goal records of 2026-10-15..11-04, 671 judged review rounds): 291 were weak - 129 answered by the author's own
model through a link of the lane the reviewer room was sent to (`same_model_first`), 113 more than 5 points under the author, 47 by an unrated
model - and each weak approval asked a second review. The reviewer was chosen right; the chain served someone else.

* **The ask** (`reader_bar`): a request may say in its spend-log metadata `reader: {exclude: [model ids], min: rating}`. A deployment reads when
  its model is none of `exclude` (the same deployment key, the same weights, or the same index key matched exactly) and its published rating
  (`rating_match`, a family match discounted) is at least `min`. `room_sticky` walks only the groups of the chain that hold a reader (its pin,
  home and start among them) and its new deployment filter keeps only the deployments that read inside them; a chain with none stands as it is
  (fail open, one journal line per caller and lane an hour). Each request it reached carries `spend_logs_metadata.rig_reader`.
* **Switch**: hooks.env `READER_BAR=on` (default) | `off` (no ask is read).
* **The index carries `names`** (`quality-index-build`): every name a key answers to is on its entry too, so a reader of the index without
  aliases.json meets an id spelled as one of them (`mistral-large-4-0` is `mistral-large-4`; a review panel refused an approval as "rating unknown").
* Replay (`tests/reader-bar.py`, `tests/reader-bar-rounds.json`: each round's lane chain from the config the gateway ran then, the models that
  answered near it, today's ratings): weak 291 -> 18 of 671 - 250 answered by an at-bar non-author reader of the round's own chain, 23 by the
  fresh-room rule the rig has had since 2026-10-26; left: 5 one-shot reviews (no room), 8 whose reader stood on another reviewer lane, 5 with
  none at the bar anywhere. No strong round loses its reader.

## 2026-11-04 (e) — a 429 on a stream the router opens holds its model

Measured 2026-11-03 13:00-14:18 UTC (spend log + journal, one gateway): `gemini-3.5-flash` on the direct `auto` group answered Google 429s about once a minute
for 78 minutes and the journal has no `quota_gate: hold` line for it, while the same 429s of non-streamed calls held their model. Reproduced on 104 with a
fake provider answering that 429: LiteLLM 1.99 runs no failure callback for a streamed call through the router (`Router._acompletion` awaits
`CustomStreamWrapper.fetch_stream` for the first chunk, and its failure is re-raised without a logged failure), so `QuotaGate` never saw it - no hold, the
call stayed counted in flight, the key's health never counted it.

* **The failure is reported** (`quota_gate.learn_open_failure`, called by `chain_deadline._make_call`): the router's failed stream open is handed to the
  gate as the event LiteLLM would have made, once (an exception the callback already learned is skipped).
* **A 429 that names another model's quota holds that model too** (`quota_gate.quota_models`): the 429 of `gemini-3.5-flash` names `gemini-3.6-flash`
  (one 20-a-day quota); with a stated end the named model is held until the same moment, from the body's own fields, for any provider.

## 2026-11-04 (d) — a learned day is counted and paced at the gateway; an agent waits 10 s at a counter's hold

Measured 2026-10-28..11-04 (spend log, final rows and `rig_failed_links`): the free account whose models allow 20 requests a day each answered
88.4 % of 1,423 attempts at 13-15 UTC with a 429 (79.2 % of 3,666 over the week); its learned day was spent by the early afternoon and the per-model
429 hold did not keep the calls away (gemini-3.7/3.8-flash on fallback links: ~35 429s an hour on 11-04 with no hold line). `model-daily-cap` parked
such a model from the spend log with a re-plan, late (11-03: `28 of 20`).

* **The day** (`call_meter`, `pool_limits.day_cap`): a model whose 429s named a per-day request limit is counted in its provider's day, one count
  per call started; at the limit it is held to the day's end (a counter hold: `lane_wait`, `room_sticky`, the cooldown view read it; `lane_wait`
  counts it far). A model that used its whole day today or on the 2 days before is **paced**: `burst` (a tenth) plus the elapsed share of the
  day's limit. The count and the last day used whole ride the holds file over a proxy restart. `model-daily-cap` parks nothing by a learned limit
  any more (`still_spent`, `learned_day_limits`, `day_limit_reached`, `counts_today` deleted).
* **The wait** (`caller_classes` `key_wait`): a request whose group the counter holds out whole waits up to 10 s for an agent (5 s for every
  other class, as before) instead of falling to the next link.
* Policy: `day_pace: {mode: on|off, burst: 0.1}`; `off` = held at the limit only. `callers: {agent: {key_wait: 5}}` restores the old wait.
* Replay of the week through the gate (`tests/day-pace.py`, a provider model that reproduces the record within 1 point at 13-15 UTC): google 429
  at 13-15 UTC 88.4 % -> 5.2 % paced (7.5 % with `off`), 79.2 % -> 4.8 % over the day; answered 477 recorded -> 658; room calls that left a
  google link 594 -> 605; the band account (learned 1000 a day, 0.4 % 429) is never held.

## 2026-11-04 (c) — `model-plan-replay`: one narrow copy of the log, one input pass for every tree, no cache; head quality by exposure

A week took 2 h 11 min a tree (2026-11-03, one gateway): every step re-read its window through the as-of CTE over the 914 MB table, and the
`--cache` of answers held 369 MB plus 148 MB of work dirs in /tmp (tmpfs). Now:

* **One narrow copy**: the run copies its window plus the readers' longest look-back (7 days) with only what the readers read
  (`spend_window.copy_select_sql`) into a table of its own schema (`model_plan_replay_<pid>`): 45,082 rows, 50 MB, 9 s for a day's window. The as-of
  CTE reads it; the planner's SQL is unchanged (a reader asking further back than the copy is listed in the result).
* **One input pass**: the snapshot files are read once (one `git cat-file --batch`: 1,118 files, 1 s); the regenerated stores (health,
  reliability, usage) are made by one generator process per distinct generator code (`generator_key`), ahead of the trees, and handed to every
  tree with that code. `run --tree A --tree B` replays the trees in parallel, one process each, under `nice` (`--jobs`, `--nice`).
* **No cache**; scratch under `--scratch` (/var/tmp, disk), removed at the end, on a timeout or a signal; a run killed by SIGKILL leaves its
  schema and directory to the next run, which removes what a dead pid left. psql is the binary itself, not Debian's Perl `pg_wrapper` (56 ms a call).
* **Head quality by exposure** (`plan_replay.exposure_metrics`): every lane call charged the failure share and failed seconds of the head the
  replay had then, from that (route, hour)'s attempts on the lane (5 or more) or on every lane; a head with no attempt that hour is unknown,
  never 0. `diff` gives the resolution |A - real| per total and marks a B - A inside it unresolved; `score run.json` adds the figures to an older
  result. The 7-day results of 2026-11-03 scored: installed 76c4f85 4.64 failed s a call (fail rate 0.120, unknown 0.146), real 5.16 (0.136),
  048b20e config head 6.99 (0.139), its effective head 5.63 (0.132); resolution 0.52 s and 0.016: the effective head's fail rate is
  unresolved, its failed seconds are not (+0.99 s a call).
* Measured: a 1-day replay of 76c4f85 and 048b20e over two trees gives results identical to the earlier per-tree runs (totals, every lane and
  timeline, effective heads, real heads, observations, agreement) in 756 s wall on a loaded host (load 19 on 12 cores). What is left is the
  planner's own work: a full plan is ~10 s of Python (`modelplan.eligibility` / `provider_map.load`), `--adapt` ~0.65 s a step.
* `tests/model-plan-replay.py` (sections 9, 10).

## 2026-11-04 — a held deployment is probed once for every lane and less while it stays dead; a request tries a deployment once

Measured on the reference gateway after the hold went live (2026-11-03 21:58-23:59 UTC): 29 calls reached held links in 9.2 held link-hours (3.2 an
hour), 600 s of callers' time lost to the ones that failed; the second review measured probes timing out at the full head timeout (9 x 151 s on one
lane in 91 min) and one dead deployment held on five lanes as five probe streams. Live at 23:28 UTC `review`'s standby (a copy of `-fb1`, by design)
and `review-fb1` were one hetzner Qwen3.8-27B under one key: a request whose head was held or cooled tried it twice in a row.

* **`quota_gate.trickle_key`**: the probe stream is per deployment (address + `identity.deployment_key`), not per (lane, link); **the wait doubles with
  every failed probe** from `TRICKLE_SECONDS` (300) to `TRICKLE_MAX_SECONDS` (3600) and goes back to 300 on an answered one (`trickle_outcome`, from the
  proxy's own success and failure callbacks; only the probe's own end counts). A dead deployment: 8 probes in 6 hours, against 72. The mark and its
  clearing rules are unchanged (two answered probes 5 minutes apart still clear it).
* **`quota_gate.once_per_request`**: a group's row that is a deployment the request already tried in another group of its chain (`chain_deadline`'s
  stamped failed links and its open attempt) is left out, as a spent provider is; a retry inside one group is untouched.
* **`identity.deployment_key`**: a directory that runs one or two letters on the family (`mistralai/mistral-large-4-0`) is the bare id's deployment.
* `tests/failing-head-hold.py` (sections 7, 8), `tests/identity-corpus.py`.

## 2026-11-04 (c) — a full plan in 5-6 s instead of 9-11 s: registry lookups and the index's match groups made once

Profiled on the reference gateway: one full plan called `provider_map.load` 867,030 times and `scoring.key_stem` 457,391 times (each of ~500 unrated
ids re-reduced every key of the index). `provider_map.entry_of` / `prefix_of` now answer each name once per registry view (a changed registry is a
new view, so nothing outlives a change of the file); `backfill_ratings` makes the index's match groups once (`scoring.index_groups`). On one gateway
under `nice`, the same staged inputs: 8.9 s / 10.6 s before, 5.2 s / 6.1 s after, the written config.yaml and every store byte-identical.

## 2026-11-04 (b) — a host with no database reads the spend log through a narrow route, not the wide `/spend/logs/v2`

`/spend/logs/v2` answers with LiteLLM's Prisma SELECT of every column - the sequential scans of the wide table that sampling could attribute were
mostly those. `spend_window.serve` is the module's own read as a request (the module's columns only, at most 31 days, a 400 for anything else, a
503 with no detail when the log cannot be read); the gateway's control endpoint serves it (`POST /spend-window`, its own token, LAN only). A host
with the route's address (`SPEND_WINDOW_URL` or `/etc/free-llm/spend-window.url`) and a root-only token (`/etc/free-llm/spend-window.token`) reads
through it; without them, `/spend/logs/v2` as before. Measured on the reference gateway: a day of five columns is 7,653 rows, 1.1 MB, 0.39 s.

* `tests/spend-window.py` (section 5).

## 2026-11-04 — one reader of the spend log: `spend_window`; model-health reads it once a run, not eight times

Measured on the reference gateway: "LiteLLM_SpendLogs" is 167,000 rows in 914 MB (451 MB metadata, 361 MB of it LiteLLM's model map), never analysed
since the database started (n_live_tup 12,111); 20 minutes of sampling gave 27 sequential scans, 5.5 M rows read an hour, the attributable ones mostly
LiteLLM's wide row SELECTs behind `/spend/logs/v2` (the rig's readers page it). model-health asked eight statements a run (two per window of 30, 120,
360, 1440 minutes), each an index range that detoasts the wide metadata: 2.7 s of the database a run.

* **`lib/spend_window.py`**: `spend_window(columns, since, until=None, key_alias=None)` - the named narrow columns of the calls in a window, in start
  order, from the database where DATABASE_URL is readable (one index range; the password in psql's environment), else through `/spend/logs/v2`
  (paged, mapped to the same columns) on a host with no database access. It also holds the narrow-copy definitions the plan replay uses.
* **model-health** reads the day once through it and counts every window from those rows, rule for rule as its statements did (SQL's NULL logic,
  `->>` text of a JSON value, the gateway's own cuts, the held link, round half away from zero): 1.0 s a run instead of 2.7 s. Its old statements and
  the new counting give the same groups on the recorded log for 3 instants x 4 windows (up to 366 groups, 10,329 calls): `tests/spend-window.py --live`.
* `tests/spend-window.py` (offline: the read, the route's paging and mapping, the counting's edge cases).

## 2026-11-03 — a failing head is a gateway hold at call time, not a reason to reorder a chain

Measured on the reference gateway (7 days to 2026-11-03): the planner changed the heads of the main lanes 26-37 times a day, and the failing mark was one of the loop's inputs - a head carries the load, collects the
refusals and loses the head, and the next one inherits them. A mark is load-dependent evidence, so it belongs where the load is: the gateway, at call time, the way a key or a model after a 429 is held.

* **`quota_gate.failing_filter`**: a link `model-plan --adapt` marks failing on its lane (`model_info.adapt.failing`, read from config.yaml by `live_timeout.failing_links` at call time, within
  `READ_EVERY` seconds) is left out of that lane's candidate list; the call goes to the next link. No config rewrite, no replan, no restart. A lane whose every link is marked holds none. One journal line per change.
* **The hold is half open** (`quota_gate.TRICKLE_SECONDS`, 300): one call per (lane, link) per 5 minutes goes to a held link - at most 12 probes an hour, enough for the share rule's 5 calls; a call that has a pin
  (`rig_pinned` on its metadata from `room_sticky`, or a sticky-class caller started at a chosen link) is never the probe; with every other link of the lane marked, spent or held the link stays usable.
* **The mark and its clearing rules are unchanged** (`latency_plan.failing_verdict`: the hour's answered share, the 6 h Wilson timeout leg, dwell, restore margin, max age) - and a flip is written at once.
* **Deleted**: `stability.step_off_failing_head` and its chain pass, `answering.head_failing`, `state.ADAPT_FAILING` and the planner's load of the marks, the `failing` leg of `ordering.head_blocked` / `stability.may_lead` / `head_failed`,
  the `--adapt` exit that asked `quota-replan` for a replan (`latency_plan.ADAPT_REPLAN`, `ADAPT_LANES_LINE`, `write.replan_lanes`) and `quota-replan`'s retry of it, and the 30-minute reorder gap (`REORDER_GAP`,
  `last_reorder`; a slow flag keeps its two-hour `DWELL`).
* `tests/failing-head-hold.py`; `tests/head-failing.py`, `tests/adapt-slow-no-replan.py` and the tests that set a mark on the planner follow.

## 2026-11-03 — `model-plan-replay`: a change to model selection judged on a week of history in minutes, read-only

A planner change used to be judged live, over days. `model-plan-replay run --tree DIR` steps a planner tree through a past window every 5 minutes on
the gateway's own record - the config snapshot repository (policy, probes, quota state and every other tracked store as of each step), the spend log
as it stood (every reader's `now()` and table rewritten to the step), `health.json`/`reliability.json`/`usage.json` regenerated as of the step - and
runs the tree's own `quota-replan` tick (`--adapt`, the replan of a moved failing mark) and a periodic full replan. It counts, per lane, head changes
per day, A->B->A returns, head life, head share of successful calls and hours lost to failed links, plus failing holds, chains holding two routes of
one deployment and lanes with no live link; `diff A.json B.json` sets two trees side by side. Nothing is written or called outside a scratch directory:
a Python audit hook refuses it and lists what it refused.

Measured on the reference gateway, 7 days to 2026-11-03: the installed planner replays to 270 head changes (the gateway really had 244; the first review
counted 224 on a slightly different window) and 115 A->B->A returns (93 real), but the replayed head is the real one at only 46% of the steps: the totals
are right, the identity of the heads is not. Not reconstructed: provider state, live probes, the guards' and deploys' replans, rooms' own traffic.

* `tests/model-plan-replay.py`.

## 2026-11-01 (e) — a model one account refuses is refused on that account, not the account; the marked lanes ask their head once

Measured the same day: an account answered one model 200 and two others 402 "this model is not included in your free usage" - the quota gate
read the 402 as a spent allowance and took the whole account out of every lane for 6 h; another account answered one model 200 and another
400 "Model id : ... , has no provider supported", and the planner headed `lead` and `last-chance` with that model (a per-model "not served"
came only from probes, and those two lanes are never probed).

* **`plan_limits.model_refusal` is the one reading** of "this account does not serve this model": a 404/410 naming a model, or a 400/402/403
  whose words say the model is not supported, not included, unavailable, has no provider or does not exist - and no word of the account (a
  balance, a budget, a key). By code and words, no provider named.
* **The verdict lives where the planner already reads a refused route**: `usable` False on the model's row of the learned-limits store
  (`plan_limits.refuse`), held `REFUSED_HOLD` (24 h), then offered again (`plan_limits.unusable` reads the hold; the planner's pool, the widen
  and audition rules and the provider recommendation all read it there). Written by the gateway's real calls (`quota_gate`, which also holds
  the model out of the candidate lists at once), by `model-probe`, and by `provider-state`'s account probe (which skips refused models and
  asks the next, three at most). `evidence.probe_verdict` reads the same words on a stored probe.
* **The quota gate holds no account for a model's refusal**: `classify_402` says `model`, `quota_402` skips it; `provider-state` judges an
  account by the calls of the models it serves, so such a refusal neither makes it `failing` nor becomes its last error.
* **`lead` and `last-chance` ask their head once** (owner, 2026-11-01; `marked.head_answers`): with the planner's prober, only when nothing
  shows the head answering and only when the call costs nothing the lane does not already pay for; a refusal of that model files the verdict
  and the next link heads; `HEAD_PROBES` (3) heads at most per lane and run. A preview reads the stored verdicts and asks nobody.
* `tests/model-outside-plan-402.py`, `tests/model-refused-by-account.py`.

## 2026-11-01 (d) — one reading of a route's speed per lane, and a head bound soft by 20% for a well-timed route

Measured on the reference gateway (`reliability.json` 3-day `_latency`, 2026-10-31, and `model-plan --check --no-verify`, read-only): a route
with 2,840 timed calls (p50 3.3 s, p95 28.0 s) was kept off `interactive` (25 s bound) by a 12% excess and by a one-call catalogue probe
(`_unproven`, +8 lead penalty); an untimed route rated under the lane's floor took that lane's standby from it; and "is this route fast enough
here" was answered by several rules that disagreed (a box read on lanes that never write one, a p50 leg in one rule only).

* **`ordering.read_p95` is the one reading of a route's speed for a lane** (the step p95 inside a time-box only on a room loop lane, which is
  where a box is written) **and `ordering.bound_leg` the one answer** (p95, p50, late - the late leg however few answers the route has).
  `over_lane_bound`, `tail_of`, the speed-first rank, `lead_reasons`, `clearly_faster`, the stalled pick and the tie groups read them;
  `evidence.slow_tail`, `_slow_by_p95` and `ordering.measured_p95` are gone. At `bound_tolerance: 0` no chain moved on the reference gateway.
* **A route timed by real traffic (`LATENCY_MIN_CALLS`) is not judged by its probe**: no `_unproven`, no zero speed score.
* **`fast_second` hands the standby only to a timed route at or above the lane's floor.**
* **The bench patience rules are gone** (`max_step_seconds`, `tail_step_seconds`, `stores.step_seconds` / `patience_for`,
  `settings.DEFAULT_PATIENCE`, the `_over_budget` flag); `model-value` keeps its report without a tier ceiling.
* **Policy `bound_tolerance` (default 0.2; 0 = the strict bound)**: a route with `TIMEBOX_MIN_CALLS` (100) timed calls whose p95 is at most that
  share over a lane's head bound counts as inside it. Only the p95 leg; no row timeout moves. On the reference gateway it admits the route
  above to lead `interactive` (it still does not lead: another route's expected wait is shorter) and changes no chain.
* `tests/soft-time-bounds.py`.

## 2026-11-01 (c) — a provider failing on its probe models stays planned where its paid switch or a mark names it

(b) below took a `failing` provider out of every lane. The verdict was its probe models': on the same gateway a direct call of another model on
the same key answered 200 with the account's allowance untouched, and `tests/test_key_health.py` holds the owner's rule that a subscription
answering 403 to an off-plan probe model stays planned.

* **`preview.gather`: out of the planning everywhere = paused or its key refused (account facts); `failing` takes out only a provider that the
  panel's free list alone names.** A paid switch or a lead / last-chance mark keeps a failing provider, its models judged one by one by their own
  verdicts; the run says "fails its probe models - planned still" instead of "out of the planning".
* `tests/marked-lanes-skip-providers-out-of-planning.py`: key refused and paused are out of `lead` and `last-chance`; failing with a paid switch
  and marks stays and heads both; an unmarked free provider failing is out.

## 2026-11-01 (b) — a provider out of the planning heads no lane, whatever its paid switch or marks say

Measured on the reference gateway (`model-plan --check --no-verify`, read-only): the run printed that a provider was "refusing everything (HTTP
403) - out of the planning", then put it straight back through its paid switch, and its model headed `lead` (the presiding service) and
`last-chance` through the provider's marks. The previous change made it visible: until then a held fallback had taken `lead`'s head slot.

* **`preview.gather`: one set of providers out of the planning - paused or refusing everything (`failing_providers`, an invalid key
  included), under every name its account goes by - and nothing brings one back:** not the paid switch (it subtracted only an invalid key),
  not a last-chance or lead mark (they subtracted the basket names only). A paused provider with its paid switch on is out too.
* `tests/marked-lanes-skip-providers-out-of-planning.py`: through `gather`, `build_pool` and the marked lanes' selection, a provider marked first
  that refuses everything, or is paused, heads neither `lead` nor `last-chance`; the next marked one does; answering, it heads both again.

## 2026-11-01 — a held fallback no longer takes the head slot, and a head over its lane's bound is not held by the dwell

Measured on the reference gateway (`model-plan --check --no-verify`, read-only): the planner proposed a newcomer rated 78.2 for the head of `strong`
(floor 70, head bound 120 s). A live fallback rated 17.5 (3 measured calls), in the lane for under 24 h, took back the newcomer's slot - the head
slot - so the head hold compared the live head (77.7, p95 219 s) with that fallback and kept it; the run after, the dwell kept it against the
newcomer. Three rules decided "does the head keep its place" and disagreed: `plan_gate.hold_members` and `keep_head_tenure` never held a head
that may not lead for the dwell, `hold_head` did.

* **`plan_gate.hold_members`: the head slot is the live head's alone.** A held fallback takes the slot of the weakest newcomer behind the head;
  when its only slot would be the proposed head, the head hold (`lead`, `stability.hold_head`, now run once inside) first decides between the
  newcomer and the live head - a newcomer that does not lead is a fallback's slot, one that leads leaves the fallback out. The live head takes
  its head slot back only while it `may_lead` (floor, head bound, answer evidence: the admission `keep_head_tenure` uses), not only inside the bound.
* **`stability.hold_head`: a head over the lane's bound gives way at once to a challenger that `may_lead` inside it (`within_bound`, measured
  tail), not after the dwell or by the margin.** A challenger under the floor or not timed does not move it.
* **The plan names both head candidates with rating and latency and why the head held or moved** (`strong: head A (rated 78.2, p50 11.1 p95
  130.6 s (3999)) against the live head B (rated 77.7, ...) - the challenger leads: ...`), the provider-diversity path included.
* `tests/held-fallback-takes-no-head-slot.py`; `tests/lane-heads-capacity-bound-apart.py` no longer expects the dwell to hold a head over its bound.
  After, read-only on the same gateway: `strong` is led by the 78.2 route (step p95 45 s inside its time-box), the slow head is its `-fb2`.

## 2026-10-31 (b) — `strong`'s head is cut at its own bound, and the plan says when the speed bound wins over keeping lanes apart

Measured on the reference gateway (spend log, 7 days to 2026-10-31): the head of `strong` (p95 219 s against its 120 s bound) answered 500 of its
3,989 calls after 120 s, p90 138 s; a room waited 69 s on it on average against 35 s on the model heading `code`. Its row's 120 s `timeout` is per read
and `stream_deadline` held only links and the heads of lanes with a clock of their own, so a head that streams its thinking was never cut.

* **`lane_roles.waits`: a head bound AT the link timeout is a clock too.** `strong` and `reasoning` (bound 120 s) cut their head at the lower of the
  bound and the room's first-token budget (120 s) and carry a 270 s chain budget on their rows (head + one link + 30 s, inside the room's 300 s);
  the gateway's `stream_deadline` then hands a head with no answer by 120 s to the next link.
* **`lane_order.bound_wins`: where every other model of a lane's rating band is over its head bound, the lane kept apart (`apart_from`) takes the same
  model and the report says so.** The rule already chose only among heads inside the bound (`head_order`); the report said only "no other model of
  its rating band may lead here".
* `tests/strong-speed-bound-over-apart.py`; `tests/lane-needs-by-role.py` and `tests/hung-head-first-token.py` know `strong`'s and `reasoning`'s clock.

## 2026-10-31 — a deployment that refuses a parameter is learned and fixed in place, and a walk ends when its caller has gone

Measured on the reference gateway (spend log, `rig_failed_links`, replayed read-only): 267 of the 960 `lead` calls of 10-26..31 (10 / 129 / 16 / 34 / 63 / 15 a day) failed their head in 0.5 s with HTTP 400 `invalid temperature: only 1 is allowed` and fell to the slow links; the row's `drop_params: true` did not drop it. After a link hung for its 300 s the chain also kept opening links while its caller (300 s deadline) had hung up.

* **`param_refusal` (new), applied in `chain_deadline`: a 400/422 that names a tuning parameter the request sent is filed under `<basket>|<model>` (the identity layer's key; store `param-refusals`) and the same link is tried again at once without it.** The refusal's own words give the value: `only 1 is allowed` sets it, anything else drops it. Later calls to that deployment are fixed where the router has chosen it. A fact is believed for 3 days, then the parameter is sent again and relearned inside the call. No provider or model name in code; `rig_param_fixes` on the spend row.
* **`chain_deadline`: the budget is the smaller of the lane's and the caller's `x-rig-deadline` (epoch seconds), and a request that is not streamed whose client has disconnected opens no further link (`rig_client_gone`).** Streams are left to LiteLLM, which cancels them itself.

## 2026-10-26 (d) — a provider the policy has no capacity line for plans at its declared day, and a head over its lane's bound gives way

Measured on the reference gateway (`model-plan --check`, read-only, counted as below): providers with a head that passes - `strong` 0,
`code` 1, `reasoning` 2, `review` 2, `plan` 2 (OpenRouter's free band was spent that day; it adds one to `code` and `reasoning` when it is
not). The route rated highest on `strong` (78.2 agentic, 5,178 calls in 3 days as a fallback) was refused as a head of every lane for "daily
allowance 0": its provider was added from the panel, `capacity:` has no line for it, and a missing line read as 0 while the registry
declares 2,000 a day. After: `strong` 1, `code` 2, `reasoning` 3, `review` 3, `plan` 3.

* **`modelplan.limits.capacity_for`: no policy line -> the registry's declared day (`provider_map.declared_day`: `our_day`, else `day`),
  else 0.** `lane_policy.recommend_for` reads the same helper. Cloudflare's `our_day: 6000` was its request-size cap in tokens (`request_cap`
  holds it) and is gone: its day is the documented 100.
* **`stability.within_bound` (in `hold_head`): a live head whose real p95 is over the lane's head bound gives way, after the dwell, to a
  challenger whose measured tail meets it.** `strong` kept a head of p95 197 s against its 120 s bound because the challenger (rated 0.5
  higher, step p95 50 s) was not 5 points better; `keep_head_tenure` already let such a head go. Members behind the head are not judged by it.
* **`strong` is kept apart from `code` (role `apart_from`), and a lane is kept apart from the model that serves at least half of another's
  calls (`lane_served.serves`), not only from its head.** A room escalated from `code` met the model it had worked with (`code` 41% served
  by `strong`'s head). Where no peer of the rating band may lead, the head stays and the report says so.
* **The report's `providers with a head that passes` counts a route only when the lane's head rules admit it (`preview.lead_block`:
  floor, head bound, a day a room spends in minutes, an answer seen lately), not on a lead penalty of 0 alone.** `strong` "passed" on
  a provider whose only candidate had a p95 of 197 s against 120 s; `--verify` said none, `--check` said one.
* `tests/lane-heads-capacity-bound-apart.py`; `tests/review-lane-overall.py` knows the `strong` role's field.

## 2026-10-26 (c) — the proxy restarts only for what a restart alone can apply, and a lane's head keeps its tenure

Measured on the reference gateway over the 7 days to 2026-10-26: 146 starts of the proxy, 106 of them asked by the planner. Since rows go
in live (2026-10-25) the planner still caused restarts three ways, and a replay of the week's 552 config snapshots under the new rules
leaves 24 restarts (3.4 a day), every one an install, the operator, a crash or a change only a restart takes; under the 2026-10-25 rules
the same week gives 37.

* **`live_timeout.apply_rates` (called from `chain_deadline`'s attempt hook): a row's `rpm`/`tpm` go onto the router's deployments in place
  when config.yaml changes; `litellm-reload` has no rpm/tpm "soft" hash any more.** Every one of the 166 config changes of the week moved
  an rpm/tpm share, and that drift restarted the proxy every 6 h (13 restarts in the replay). `tests/live-rates.py`.
* **`litellm-reload`: a live apply compares config.yaml with what the proxy started with (`state["parts"]`), not with the running copy; every
  row it does not apply says why; a proxy that does not answer `/model/info` is asked 3 times; a restart for a change outside the rows names
  the parts that changed (`digest_parts`: each setting, the `.env`, each module).** 2026-10-25 08:40 and 09:07: `plan-fb2` changed model, the
  copy pruned it out of `content_policy_fallbacks` (a key the proxy never re-reads), and two restarts followed for rows alone, without a word.
  `tests/reload-live-rows.py` sections 2, 4 and 6.
* **`gateway_store.stamp_heads` (every config writer) stamps `model_info.head_since`; `stability.keep_head_tenure` (the last step of `_hold`)
  puts a live head that still works back in front until it has held the head `stability.dwell_hours` (24 h).** 222 head changes in the week,
  89 of them back to a head that had left the lane in the 6 h before: the dwell counted from when the route entered the lane, so a member of
  many days that took the head an hour ago could be moved by the next swing. A head that fails, may no longer lead, lacks a measured
  requirement or loses its provider to another lane's head still goes; `head_since` is not part of a row's digest (no restart, no live row).
  `tests/head-tenure.py`.
* **Review fixes (same day).** `litellm-reload --publish` (every start, whoever makes it) records what the proxy starts with, and that
  record - not this tool's own - is what a live apply is checked against: a write that put back the settings of before a Restart=always
  or memory-watch start no longer passes as unchanged (`tests/reload-live-rows.py` 7). Rows in the proxy's database take the file's
  rpm/tpm through `PATCH /model/{id}/update` (a dropped number: out and in under the same id), since the in-place update cannot reach
  them (8). `apply_rates` keeps its marker on each Router, drops a moved deployment's cached concurrency semaphore, and reads rpm/tpm
  through `live_timeout.whole_rates` (15.0 is the int 15 - LiteLLM's pre-call rpm check skips a float; 2.5 is no rpm)
  (`tests/live-rates.py` 6-8).

## 2026-10-26 (b) — a held lane member is the row of the provider it really is

* **`ordering.live_owners` / `ordering.member_rows`: the hold (`stability.hold_members`, `marked.hold_marked`) matches a live deployment to a catalogue row of the provider its
  `litellm_params` name (`provider_map.names_of_params`, the resolver the writer's guards use), not to any row with the same route string; `preview.build_pool` passes the spent rows
  (`state.SPENT_ROWS`) through the same scarce, lead-only and last-chance doors as the pool.**
  Measured 2026-10-26 on one gateway: every `model-plan --apply --write` from 01:10 was refused ("last-chance deployment(s) sit in a lane other than `last-chance`: review-fb1,
  plan-fb5: openai/Qwen/Qwen3.8-27B") and the live config froze. The live links were a free provider's; a provider marked `strong_last` serves the same id under the same `openai/`
  prefix, and its row - spent for the day, set aside before the last-chance split and so never split - answered for them in the hold, stayed in their place and was written with
  its own endpoint. With the fix the same run proposes no last-chance offender. `tests/hold-member-identity.py` holds it, and reproduces the old refusal from the old keying.

## 2026-10-26 — a room's lane cuts a silent head in time, and the hang is charged to the route that hung

* **`lane_roles.first_token_budget`: the head of a lane that waits for its answer and that a room runs steps on (`plan`, `review`) is cut at the room's patience less the
  margin and one link (300 - 30 - 120 = 150 s), with a 300 s budget; `stream_deadline` now also bounds the head of a lane with a clock of its own (`chain_budget` on its rows).**
  Measured 2026-10-26 on one gateway: the head of `review` gave its first token at p50 197 s and p90 253 s (217 of 271 answers in 7 days after 150 s; every other head of `plan`
  and `review` at p90 60 s or less). Its row's timeout was 300 s, the room client's own, so a slower call fell to the next link at ~300 s - the moment the room hung up. LiteLLM
  logged that link as `success` with 0 tokens and error class `ClientDisconnected`: 363 such rows in a day, the link open about a second in each; six rooms gave up and three
  stalled. A lane whose caller is patient (`review-static`, `arbiter`, `plan-paid`) keeps 300 s / 450 s; a host whose room client waits longer states the lane's `patience`.
* **`chain_deadline`: an attempt that failed and was followed by another is stamped on its request's row (`spend_logs_metadata.rig_failed_links`: model, group, api_base,
  seconds, error class and code, `capped`).** The spend log keeps one row per request, so the head above was in no row at all.
* **`model-health`: kinds `empty` (3 tokens or fewer back for a question of 2000 or more, from a text model) and `hung` (the client hung up with nothing while this route's own link
  held the call, at least 60 s and half of the request) count against yield and blame, with `broken`; a stamped `broken` attempt counts for the route that failed it; a client gone
  while an earlier link held the call is charged to nobody (`client_gone_24h`). The short-answer note (`answer_note`) is gone.** The note was only a note because the short answers
  were mostly the client hanging up on the wrong link: of 411 such rows in that day, 392 were those. `latency_plan` reads the same: the stamped timeouts and a held hang are
  failures of the lane's failing mark, an empty answer is a failure of the mark but no timeout, a client gone on another link's time is no sample, and none of them is a latency.
  `tests/hung-head-first-token.py` holds it; `tests/lane-needs-by-role.py` holds the new clock of `plan` and `review`.

## 2026-10-25 (j) — health.json names the window its client-fault count covers

* **`model-health`: `client_faults.window_minutes`, the fast step whose result `client_faults.window` holds (0 when no fast step read ok).**
  Measured 2026-10-19 in an operator's digest: `window` is the count of the last fast step that read ok (the widest of 30, 120, 360 min) but health.json stated that width nowhere;
  `windows.fast_minutes` is the widest window any route needed, 30 on a quiet fleet while the count covered 360, so the digest could only print "in the fast window (its width is
  not in this health.json)". `tests/model-health-client-window.py` holds it for a run where the 360 step answered, one where only the 30 step did, and two between.

## 2026-10-25 (i) — `modelplan.state.FLOWS` lists `callback_rows` as a POLICY_CACHE reader

* **`FLOWS['POLICY_CACHE']['readers']` gains `callback_rows`, and `tests/state-flows-match-the-code.py` derives the table from the planner's source and fails on any difference.**
  Measured 2026-10-25: `callback_rows` (`modelplan/write.py`, the `interactive` lane's room gate, 2afa97f) reads `POLICY_CACHE` and the table did not say so; no test compared it with
  the code, so the core's suite stayed green while a consumer holding the same table as a golden file could not pass. Three singletons that are used and have never been in the
  table (`AUDITIONED`, `MARKED_MODULES`, `SPENT_ROWS`) are named in the test as left out; a new singleton must go in FLOWS.

## 2026-10-25 (h) — a timer restarted mid-uptime schedules its next run

* **Ten timers that counted only from boot and from their own service also get `OnActiveSec=` (their `OnBootSec=`).**
  Measured 2026-10-25 on the reference rig: three timers with `OnBootSec=` and `OnUnitActiveSec=` sat in SubState=elapsed with no next run for about five hours after a restart window
  restarted them mid-uptime (the boot point is behind them and the service had not run since, so there is nothing to count from). `OnActiveSec=` counts from the timer's own start.
  The ten: last-chance-scrub, litellm-reload-recheck, quota-replan, model-daily-cap, model-guard, model-health, model-refusals, model-repair, ollama-watchdog, quota-watch.
  `tests/timers-count-from-their-own-start.py` holds it for every timer.

## 2026-10-25 (g) — the proxy's job stagger is off

* **`modelplan.rows.proxy_general_settings`: `general_settings.scheduled_job_stagger: {enabled: false}` unless the operator wrote the key.**
  Measured 2026-10-25 on one gateway: at 01:00 UTC, the start of the repeated hour at the end of summer time, the running proxy grew from about 1 GB to its 4.5 GB limit within two
  minutes and was OOM-killed, and so was every restart in that hour (3 kills; readiness unanswered for minutes). A stack sample showed the event loop in the scheduler's catch-up loop
  (`Job._get_run_times`) under LiteLLM's offset trigger, which adds its offset to a zone-aware fire time in wall-clock arithmetic: in the repeated hour that lands an hour early, so
  every next fire time is in the past and the loop never ends. A stagger spreads replicas apart; one process gains nothing from it. `tests/proxy-stagger-off.py` holds it.

## 2026-10-25 (f) — a parked model whose count still reaches its limit is not restored

* **`model-daily-cap`: `still_spent`.**
  Measured 2026-10-24 on one gateway: a block dated in its provider's day (which ends 7 h after UTC midnight) was read back in the UTC day of another provider of the same catalogue id
  (`route_for` takes the first), so every 30-minute pass from UTC midnight restored it and parked it again ("21 of 20 in a day"), rewrote the policy and re-planned with an urgent
  reload: 14 passes, 11 gateway restarts, until the provider's own day ended. A block whose route still reaches the limit its provider named stays. `tests/daily-cap-restore-holds.py`
  holds it.

## 2026-10-25 (e) — a changed lane member goes in live; restarts get a daily budget

* **`litellm-reload`: `apply_live` (`/model/new`, ids `free-llm-live-<row digest>`), `sync_live` (`/model/delete`), `--publish` stamps the start and empties the database of them; `RELOAD_LIVE_APPLY` (1), `RELOAD_DAILY_RESTARTS` (6), `RELOAD_DRAIN_POLL_SECONDS` (2).**
  Measured 2026-10-25 on one gateway over 24 h: 39 starts of the proxy, 33 of them asked by the planner, and every one of those 33 changed rows alone (a new `-fbN` link, a head that
  changed model); nothing else in the config, its `.env` or its callbacks had changed. 34 of the 35 drains before them ran out at 150 s with requests in flight, so each restart cut
  live calls. A row the running proxy lacks now goes in through the proxy's own model API (it keeps models in its database, `STORE_MODEL_IN_DB`), is checked on `/model/info`, and the
  config that was read becomes the running copy; the proxy's 30 s reconcile drops what the new config left out. Anything less is taken back and the old path (lazy hold, coalesced,
  drained restart) runs. A live row the config later drops is deleted; at the next start the file carries them all. What is left to restart for is bounded: once the proxy has
  started `RELOAD_DAILY_RESTARTS` times in 24 h, churn (rows that could not go in live, the rpm/tpm drift) waits for the window; a change outside the rows (an install, a new callback),
  an urgent one, a forced one and a repair a room depends on never wait, and all count. A deferred urgent restart stays urgent in its callback; a deferred restart asks every 2 s,
  not 30 s, for a quiet moment. `tests/reload-live-rows.py` holds it.

## 2026-10-25 (d) — a lane for a person's own client: `interactive`

* **`lane_roles`: role `interactive` (fields `patience`, `rooms`, `prefer_vision`; rank `[latency, floor]`), a default lane (`settings.DEFAULT_TIERS`); `room_gate` (new callback).**
  Measured 2026-10-25 on one gateway, one day: the head of `strong` answered 1,724 calls at 44.7 s on average with 55 failures (timeouts at 120 s, then a fallback at ~37 s); `code` was
  served at 3.4 s, 3.7 s, 20 s and 36 s; a browser assistant with a 60 s client timeout on either got nothing back on its slow calls, and rooms share both lanes. The new lane needs tool
  calls, takes the median agentic rating of the tool-calling pool as its floor (50.8 there: the ratings are two clusters, the lower quartile, 16.2, sat in the low one), and among ALL the
  routes at or above it the shortest expected wait leads and orders the chain (`ordering.expected_wait`: p90 when it answers, the head's timeout when it fails, by the failure share; waits
  within 20% or 2 s are equal and then image input goes first). Latency outranks the rating here and nowhere else, and never under the floor. A 60 s patience gives the lane a 50 s chain
  (`model_info.chain_budget`, which `chain_deadline` now honours when it is shorter than 240 s), the head cut at 25 s and every link given 25 s; `--adapt` never grows the head past that
  share (`latency_plan.ceiling_for(budget=)`). A room's key (caller class `agent`) gets `403` on it. A legacy policy list (`require_tool_calls`, ...) no longer decides fields of a role
  added after it (`lane_roles.AFTER_LEGACY`). `tests/interactive-lane.py` holds it.

## 2026-10-25 (c) — every row of the config carries its price class

* **`modelplan.writer.stamp_price_class`, called by `write.assemble` on the config it writes.**
  Measured 2026-10-22 on one gateway: `model_info.price_class` was on 77 of 123 deployments and missing on 46 - a hand-written lane (7 rows), another (6), the pay-as-you-go queue (8)
  and two dozen single-row aliases - and a reader that finds none reads `unknown`, which is money. The rows the planner did not generate (hand-written aliases, a pin's copy of one, a row
  an older planner wrote) are now stamped by the rule `as_entry` stamps its own rows with (`quota.price_class_of`, `identity.price_class`): from the catalogue row of the same deployment
  when the run planned from one, else from the account; the row's own cost fields are not read (a hand-written zero is nobody's price, and the queue written at cost 0 is `unknown` or
  `priced`, never free). A row that has a class keeps it. `docs/contract.md`'s "every row carries `price_class`" now holds for every row. `tests/price-class-every-row.py` holds it.

## 2026-10-25 (b) — a listing's price does not empty a free account's basket; a provider added from a panel is merged

* **`provider-discover`: `host_policy`, `free_account` (asks `identity.price_class`), `reachable_rows(free=)`; `provider-apply.discover` and `install.sh` run `--merge`.**
  Measured 2026-09-22 on a clean container with one free-tier key: the provider's listing had started to carry `pricing` (its paid tier's list price) and discovery kept 3 of 11 models (two
  speech models and a 4k one) while three of the dropped ones answered 200 on that key in the same minute; `--write` then replaced the 11-row basket `model-catalog` had built, and every lane was
  planned from the 3. A price on the listing of an account `identity.price_class` calls free for an unpriced model (in `free_providers` and not metered, a dollar budget, a local runtime) is
  no longer a gate; a `usage_based_only: true` row is still dropped, and a metered account still drops what it prices. `provider-apply` (a provider added from a panel) and `install.sh` merge
  into the basket, as `model-refresh` already did. `tests/discover-free-account-price.py` holds it.

## 2026-10-25 — a head asked seldom on a lane is judged by its last calls

* **`latency_plan.failing_verdict(outcomes=)`, `failing_marks`; `answering.head_failing_rules` (`streak`); `settings.HEAD_FAILING_STREAK`; policy `head_failing.streak`.**
  Measured 2026-10-24: a review lane's head failed 2 calls of 2 in one reviewer while two links answered 28 and 27, and it stayed head of `review` and `plan`. The mark needed five calls in the hour, and a
  room pins the link that answered after a few falls (`room_sticky`), so a failing head gets two or three calls an hour from rooms and never reached it. Now, with fewer than `min_calls` calls on the
  lane, the route's last `streak` (2) calls all failing, with under half of the hour answered, mark it; its last `streak` answering, at the restore share and after the dwell, clear it. A lane with
  `min_calls` calls is judged by its share as before, so two failures in a row on a busy lane flip nothing. `tests/head-failing.py` holds it.

## 2026-10-23 (b) — a lane head that fails nearly every call steps down

* **`latency_plan.failing_verdict`, `failing`, `failing_marks` (`model_info.adapt.failing`, `failing_at`); `modelplan/answering.py` (`head_failing_rules`, `head_failing`); `ordering.head_blocked(failing=)`; `stability.step_off_failing_head`, `head_failed`, `may_lead` (moved from `writer`); the `_step_off` pass of `chain.PASSES`; `served.demote_non_serving_head` and `write.adapt_main` read the rules; policy `head_failing:`.**
  Measured 2026-10-23: a condensing lane's head timed out on 36 of 37 calls (its fallback answered 116 of 116) and another lane's head on 27 of 28, and both stayed head all day; every condensation waited
  120 s on the dead head and many ran out of their 240 s chain. Three rules already asked whether a head answers (the demotion of a head that did not serve a room lane over 24 h, the reliability buckets
  over whole days, the answer evidence of a route that is not leading yet) and none looks at the last hour of one lane. Now `--adapt` marks a (lane, deployment) failing when it answered under half of at
  least five calls there in the hour (the failed rows keep their lane in `build_stats`); the mark is set at once and cleared after two hours at 65% answered, with the slow flag's reorder gap. A marked
  route may not lead the lane (`head_blocked`), the head it sits on gives way to the first link that may lead on any lane, not only a room's (`step_off_failing_head`), and it goes behind the links that work,
  kept in the chain. A lane whose every link is marked keeps its head. The numbers are one block (`head_failing:`; defaults are the planner's demotion numbers, 50%, five calls, margin 0.15), and the demotion
  of `served` reads them too. What changes in a plan: only a lane that has a marked head; the marks reach the planner through the live config, so a gateway on an older `latency_plan.py` sets none.
  `tests/head-failing.py` holds it.

## 2026-10-23 — a provider's day has one owner; an empty setting is an unset one

* **`day_window.py` (`window_in(zone, now, at)`, `day_after`, `starts_at`, `arrived`, `next_reset`, `zone_known`, zone `rolling:<hours>`); readers folded: `model-guard.next_reset`, `model-daily-cap` (`owner_cap_pauses`, `check_pauses`, `day_after`/`tomorrow` deleted), `quota_gate` (`_paused`, `_next_midnight` deleted, `learn_429`), `modelplan.quota` (`paused_now`, `quota_pauses`), `modelplan.writer` (a pin's `until`), `policy-drift` (`still_paused`), `quota-watch` (`{day_start}`, the pace of a window, the money ceiling, a credit day), `quota_state` (`_day_bounds` deleted, `refill_bounds`), `plan_limits` (a provider's probes of the day), `tool_probe` (the probe ledger).**
  Measured 2026-10-22: a provider's day ended at five different instants depending on who asked - `model-guard` paused until 00:00 UTC (a pause on a Pacific-day provider ended 7-8 h away from the real
  reset), the pauses of `model-daily-cap` and the planner's `paused_now` compared the UTC date, `quota_gate._paused` read a `retry_after` as UTC "on purpose", the probe ledger was keyed by the UTC date while the
  counters beside it counted in the provider's own day, and a handful of daily counters took the host's local date (a +03 clock). Kyiv leaves summer time on 2026-10-25: anything with a fixed offset is an hour
  off from then. Now every one asks `day_window`. What moves: a `paused:` date and a per-day hold end at the provider's own midnight (a zone-less provider: 00:00 UTC, as before; a Pacific provider: 07:00 or 08:00
  UTC instead of 00:00 UTC); the owner's cap pause (`owner_cap_pauses`) lasts to the provider's next date; the money ceiling (`paid_daily_usd`) counts and renews in the provider's day; the pace of a window
  that lasts more than a day is held to the end of the provider's day; the probe ledger now carries a `day` per provider (an old ledger with only `date` reads as empty once); `gateway-restarts.json` `per_day`,
  `model-health`'s `rest_day`, `model-watch`'s `day` and `litellm-unpin`'s date are the UTC calendar's, not the host's. `adapter.day_zone` may be `rolling:<hours>` (no registry entry uses it yet). A refill clock
  (`adapter.quota.credits.refill`: `tz`, `at`) is the same day starting at a clock. `tests/day-one-owner.py` (each reader against hand-written UTC instants, for a UTC provider, Kyiv on the 25 h day 2026-10-25 and the
  23 h day 2026-03-29, and a rolling window) and `tests/day-boundary-scan.py` (the AST of `litellm/` and `lib/`: no `replace(hour=)`, `timedelta(days=)`, `// 86400`, host-local date or fixed offset outside
  `day_window.py` except the allow-listed labels, each with its reason) hold it.
* **`lib/env.py` `first_set`, `environ`, `setting`; `callers._setting`; `budget_gate`.** The rig decided "an empty value is unset"; the core let `NAME=` win over hooks.env and the default (and `float("")`
  died on `CHAIN_DEADLINE_SECONDS=`). Now one rule, `first_set`: a blank line in the seeded hooks.env, a blank `Environment=` and a blank variable all fall through to the next source and the default.
  What stops working: `FREE_LLM_NOTIFY= tool` no longer switches the hook off (name a hook that does nothing: `FREE_LLM_NOTIFY=/bin/true`), and `LEAD_CALLERS=` / `LAST_CHANCE_CALLERS=` empty no longer fit no
  caller (name a pattern no alias has). `tests/settings-empty-value.py` checks the helper and the readers that go through it, and counts the 98 remaining `os.environ.get(NAME, default)` readers in
  `tests/environ-default.baseline` (may fall, never rise); the proxy-loaded modules among them cannot import `lib/env.py` and are the next step.

## 2026-10-22 — a caller belongs to one class, and the class says whether it is pinned and how long it waits

* **`caller_classes.py` (the table), `callers.class_of` / `class_policy` / `key_metadata`; `ROOM_STICKY_CALLERS` and `LANE_WAIT_CALLERS` deleted as switches; `caller_classes.py --migrate`, run by `install.sh`.**
  Design `client access belongs to the core`, step C2. Four classes: `agent` (a room: `AGENT_CALLERS`, `room-*`; pinned, waits the chain), `service` (`SERVICE_CALLERS`, none; waits, not pinned),
  `client` (a person's tool: `CLIENT_CALLERS`, `client-*`, or a key's metadata `free_llm_class: client`; pinned, waits at most 20 s from its first failed walk), `other` (the rest, the master key
  included; not pinned, waits the chain). The class is read only from what the proxy set (`key_metadata`: the proxy object's `metadata`, else `user_api_key_metadata` of the proxy-named dict, never the
  body's); a key's metadata may name `client` and nothing else (it can only move a key down; `agent` and `service` are host patterns), and `rung` and `lead` stay host patterns (`LAST_CHANCE_CALLERS`, `LEAD_CALLERS`). The policy's `callers:` block
  overrides a class's `sticky`, `wait` and `price`. `room_sticky.sticks` and `lane_wait.waits_allowed` / `wait_callers` are gone: both ask the class. A hooks.env that still sets the two old settings
  is translated once by `install.sh` (the old lines stay as comments): patterns that were pinned and waited become `AGENT_CALLERS`, the rest of the waiters `SERVICE_CALLERS`, the rest of the pinned
  `CLIENT_CALLERS` (and, because those patterns never waited and a client waits 20 s, `callers: {client: {wait: 0}}`; a host that wants the short wait deletes that line), and a narrowed
  `LANE_WAIT_CALLERS` adds `callers: {other: {wait: 0}}` to the policy. The policy is written first and hooks.env after, with nothing changed when the policy file is missing or cannot be written;
  a new setting the operator already has in hooks.env is never overridden by an appended line (the old lines are only commented out); a symlinked hooks.env stays a link. A key's own metadata may name
  `client` only - it can only move a key down; `agent` and `service` come from host patterns. hooks.env is parsed again only when its stat changes (a request reads a dozen patterns). Measured on one
  gateway (spend log, 7 days to 2026-10-21, 186 room keys): `tests/caller-classes.py` runs the rig's two settings through the translation and every key alias of that log, on both routes, is pinned and
  waits as before, `rig-ide` included; `workstation`, `pc` and any new client key are pinned (new), and wait 20 s once `client: {wait: 0}` is taken out.

## 2026-10-22 — which lanes a person's tool may call is role data, published; every written row says what it may cost

* **`lane_roles` field `client`, `client_view`, `client_lanes`; guard.json `lane_roles{}` (`lane_rules.publish_roles`); `model_info.price_class` and `model_info.client` on every written row.**
  Design `client access belongs to the core`, step C1. A client key's lanes were a hand-written list (`workstation-key`, the rig's `idekey.py`: every model). Now the role says it: `code` and `strong`
  `agent` (an agent loop with tool calls, a person waits on every step), `reasoning` `think`, `fast` `quick`, every other role `no` (`plan` and `review`: heads sized to the host's measured demand; the
  judges; `bulk`, `condense`; `lead`, `last-chance`, `plan-paid`: gated or paid by design); the policy's `roles:` block overrides it. The planner writes `lane_roles{version, written, lanes{client, shape, tools,
  category, why}}` into guard.json beside `lane_floors` (`model-guard` keeps it through its rewrite) and stamps each row's `model_info.client` (its lane's value) and `model_info.price_class`
  (`identity.price_class`: free | included | priced | unknown; a row nobody priced is `unknown`, never free, and an included row is written at cost 0 like a free one - the mark is what tells them
  apart). Nothing reads either yet: new keys in guard.json and model_info only. A row whose `price_class` flips is a changed row to `litellm-reload` (a restart, held like any other row change), on purpose: the mark is read from the rows the proxy holds, and a stale `free` would serve a row that has become priced. `tests/lane-floors-published.py` section 5, `tests/paid-window-free-rows.py` section 7.

## 2026-10-22 — the caller is what the proxy says it is, never a field the client wrote

* **`callers.request_meta` / `alias_of` / `key_of`; `lane_wait` asks `callers.alias_of`.** `request_meta` read `metadata` before `litellm_metadata`. On `/v1/messages` `metadata` is the request body's own field
  (LiteLLM 1.99.0 `proxy/litellm_pre_call_utils.py`: the proxy names its dict `litellm_metadata` on that route), so every per-caller module (`lane_wait`, `room_sticky`, `session_header`) read a client's text as the
  caller. Measured on an isolated proxy on the gateway host (a custom auth returning a key with an alias, one request per route, every hook logged): on both routes the proxy strips a body's `user_api_key_*`
  fields, so a spoofed alias did not get through on this version - but a message request whose body had any `metadata` (Claude Code sends `user_id`) was read as alias `''`, so `session_header` and the pins
  were off for it, a body `free_llm_class` survived untouched, and a top-level body `user_api_key_alias` was read for a key with no alias. The lead and last-chance gates read `user_api_key_dict.key_alias` and were never
  exposed. Now the alias and hash come from the proxy's `user_api_key_auth` object (a client cannot send an object), else from the flat fields of the proxy-named dict, and `metadata` is never read once the request
  carries `litellm_metadata`; no top-level field is read. After the change every hook of both routes reads the key's alias. `tests/caller-from-proxy.py`.

## 2026-10-22 — a lane's bars are its role's: head latency, daily allowance, and what a short allowance may do

* **`lane_roles` fields `head_p95_max`, `needs_calls_per_day`, `short_quota` (replacing `head_bound`); `lane_rules.lane_need`, `head_bar`, `below_head_bar`; `stores.lane_demand`; `ordering.tail_of`.** Owner,
  2026-10-22: gemini-3.8-flash (75), gemini-3.7-flash (74.6) and minimax-m3.1-flash (74) are not weak, and for a planner, a reviewer or any lane that needs reasoning a low daily allowance or a slow
  answer is fine. The planner held every lane to the bars of a room's work lane - a head's p95 inside 60 s, 300 requests a day (`room_lane_min_daily`), a probe answered inside 20 s - so on one gateway
  (`model-plan --check`, 2026-10-22) minimax-m3.1-flash:free (p50 86 s, p95 151 s) and the 20-a-day google models stood outside every head pool and step-5-preview led `code`, `strong`, `reasoning` and
  `review`. Measured on the spend log (30 days, `-fbN` folded; calls a day, mean / busiest day): code 1137 / 3898, strong 803 / 2722, reasoning 715 / 5005 (last 7 days 161), review 591 / 2158 (last 7
  days 159), plan 290 / 2015 (70), bulk 297 / 1117, condense 90 / 262, lead 55 / 152, fast 32 / 116, review-static 22 / 97, arbiter 10 / 41, plan-paid 6 / 19. `head_p95_max` is a role's head latency bound
  (None: the policy's `head_p95_seconds`, 60; a number; 0 none): `plan`, `review`, `lead`, `arbiter`, `review-static`, `plan-paid` 300 s (a room client's patience for one attempt), `strong` and `reasoning`
  120 s (half the chain's clock: a room waits on every step, `strong` 877 calls a day over 91 rooms), `code` and the lanes of small calls unset; a typical call (p50) must also finish inside half of a longer bound
  or the link timeout that cuts it. `needs_calls_per_day` is None (a loop lane: the old reading, the primary's share of 1.5 times the head's calls in the day, raised to the room bar), `room`, `demand` (the week's
  calls the lane is asked for, its fallbacks counted, from `lane-demand.json` or else the day's calls of the lane and its links, with the same headroom and no room bar: `plan` 83 a day -> 74, `review` 213 -> 191)
  or a number; a tier's own `min_capacity` still decides first. `short_quota` is what a model with less than that may do: `none` (behind in the chain, the work lanes' rule), `link` (in the chain at its
  rating's place, never leads) or `head` (may lead; the gateway's quota gate hands the lane on when it is spent): `plan` and `review`. A mid-chain-unsafe provider has one place in a chain (it may only lead): `chain.select` now gives it to the row that may lead, so a 20-a-day row a lane would not let lead no longer takes the place of the one with an allowance and an answer seen (the demotion on allowance used to do it by accident; the golden world fell to a model under the floor without it). A route that answered the probe slowly (gemini-3.8-flash: 20 s over one
  word, p95 47 s on real calls) is no longer sent to the tail as unproven on a lane whose bound is longer than the standard one. Live reading, same state, before -> after: `review` head step-5-preview ->
  gemini-3.8-flash (75.0, 20 a day) with minimax-m3.1-flash:free (74.0) as the first link; `plan` head gemini-3.5-flash-lite (70.9 reasoning) -> minimax-m3.1-flash:free (79.8); `arbiter` head
  gemini-3.5-flash-lite -> minimax-m3.1-flash:free; `code`, `strong` and `reasoning` heads and links unchanged. Every field is overridable per lane in the policy's `roles:` block. `tests/lane-needs-by-role.py`.

## 2026-10-22 — the gateway holds a lane that waits for its answer to the bound the planner chose its head by; a short allowance is for free rows only

* **`lane_roles.waits` / `head_timeout` / `chain_budget`; `writer.as_entry`; `live_timeout.lane_budget`; `chain_deadline.budget_for`; `lane_wait.bound_of`.** A role whose `head_p95_max` is over the link timeout (`plan`,
  `review`, `review-static`, `arbiter`, `plan-paid`: 300 s) was picked by a p95 of up to 300 s while the gateway wrote its rows `timeout: 120` and held the chain to 240 s, half of it for a head
  (`latency_plan.ceiling_for`): a slow head burned 120 s and fell to its first link on every slow call. The planner now writes such a lane's head rows with the bound as their `timeout` (300 s; the links stay
  at 120 s) and every row of it with `model_info.chain_budget` (head timeout + one link + 30 s margin = 450 s). The gateway reads the budget from the rows at call time (`live_timeout.lane_budget`, no restart):
  `chain_deadline.budget_for` gives the request that clock, `lane_wait` waits inside it, `--adapt` keeps the head's configured timeout as its base (a base over the ceiling stays). `strong` and `reasoning`
  (120 s: a room waits on every step) and every lane without a long bound keep 120 s and 240 s; `lead` keeps its own 300 s / 900 s. Overridable by the policy's `roles:` (a bound of 200 s: a 200 s head and 350 s).
* **`short_quota` is for free rows only (`lane_rules.free_row`, `stands_short`, `head_bar(.., item)`).** `plan` is `paid: any` and `short_quota: head`: a priced row, or one of a paced subscription's window, with a
  small allowance could head a room loop lane (the purse rule forbids it). A priced or paced row keeps the room bar (300 a day) as head bar and is demoted behind as before.
* **`chain.tail`: only a lane that waits for its answer (head bound over the link timeout) lets a slow probe pass.** `strong` and `reasoning` (120 s) had lost the probe-slow and local-latency tail.
* **The policy's old `roles: {lane: {head_bound: long|room}}` is read as `head_p95_max` (120 s | the standard bound)** unless `head_p95_max` is stated; the live policy on one gateway has no `roles:` block.
  `tests/lane-needs-by-role.py`.

## 2026-10-22 — `keep_apart` with no peer behind the head no longer stops the planner

* **`lane_order.keep_apart`.** With the band's only other model outside the chain (its provider is unsafe mid-chain, so it was cut from behind the head but may lead), the pass sliced `rest[:-1]` for a `last` of
  -1, found the kept-apart model "in front of a peer" that does not exist and failed on `max()` of nothing: a policy that gave `reasoning` the rule (`roles: {reasoning: {apart_from: [strong]}}`) ended the
  planning run in a traceback (reproduced on a copy staged on one gateway, 2026-10-22; the live policy gives no lane the rule). The head changes and the chain behind it stays. `tests/keep-apart-peer-outside-chain.py`.

## 2026-10-21 — the review lane is ranked by its overall rating and kept apart from `strong`'s head

* **`lane_roles` fields `weights` and `apart_from`; `lane_order.keep_apart`; the review role carries both.** A review is weighed by the reviewer's `overall` rating against the author's,
  and the planner scored the review lane like a work lane (rating beside allowance, speed and reliability): on the live config the lane's own pool held `glm-5.3-flash` (71.3) in its chain while
  `deepseek-v4.1-flash` (72.5) stood outside it. `weights` is a role's scoring weights laid over the tier's `want` (`RATING_ONLY`: the rating alone); with it the chain of `model-plan --check` on
  one gateway, 2026-10-21, went from step-5-preview 77.0, minimax-m3.1-flash:free 74.0, Qwen3.8-27B 70.5, minimax-m3.1-flash 74.0, beam-free, glm-5.3-flash 71.3 to step-5-preview 77.0,
  minimax-m3.1-flash:free 74.0, deepseek-v4.1-flash 72.5, Qwen3.8-27B 70.5, minimax-m3.1-flash 74.0, beam-free; `code`, `strong`, `reasoning` and every other lane score and order as before (no other
  shipped role has the field). `apart_from` names the lanes whose head model the lane's head and first links are not, where another model of its rating band (`head_order`: within 5 points of the
  best) can lead: the same weights on another provider are one model (`scoring.id_stem`), the replacement is no more than `apart_penalty_slack` (4) lead penalty above the head it replaces and meets
  the role's measured requirements, the displaced model moves behind the band's other models and stays in the lane; the lanes keep the planner's demand order, and a lane the run has not planned yet is read from the live config. On the same
  live reading no other model of the review band may lead (minimax-m3.1-flash:free 74.0: p95 151 s over the 60 s head bound; deepseek-v4.1-flash 72.5: no answer seen in 24 h;
  gemini-3.8-flash 75.0 and gemini-3.7-flash 74.6: 20 requests a day against the 300 a room lane needs), so the head stays step-5-preview and the report says `left alone`. Both fields are
  overridable per lane in the policy (`roles: {review: {weights: null, apart_from: []}}`). `tests/review-lane-overall.py`.

## 2026-10-21 — the planner publishes each lane's floor

* **`lane_rules.lane_floors`, `lane_rules.publish_floors`; `guard.json` carries `lane_floors`.** The floor of `code`, `review` and `reasoning` is derived on every run (a quantile of the
  routes that pass the hard checks) and was printed in the planner's report only: on the live config `floor review: derived 57` there, while `guard.json`'s `floors` held the policy's pins
  and nothing for a derived lane. A reader outside the planner recomputed the quantile from the models the gateway serves and got 59.9 (24 rated models) against 57. The planner now
  writes `lane_floors` (`{version 1, written, lanes: {lane: {floor, category, source, why}}}`; source `pinned`, `derived` or `none`, a null floor for a lane with fewer than 3 rated routes)
  into `guard.json` under the store's lock, beside `served` and `degraded`; `model-guard` keeps the key when it rewrites the file; `docs/contract.md` describes it. `guard.json` is carried
  to the mirror and the panel already, so no new store travels. `tests/lane-floors-published.py`: the shape, derived / pinned / none, the other keys untouched, the next run replaces it.

## 2026-10-20 — a spent window of money holds the priced rows of its account, not the free ones

* **`quota_state.paid_only`, `quota_state.scope`, `quota_state.holds`; the gate, the cooldowns view and the planner's pool read one rule.** Measured on the gateway: a subscription's
  pace window (3 of 2.48 percent of a month's daily share) was spent, the journal said `opencode-go is out of the candidate lists until 2026-10-21 00:00 UTC` and the planner said
  `35 model(s) left out of every lane`, while the vendor's `-free` model was in use through the vendor's own client with no limit hit: a call that costs nothing does not move a meter
  of money. The gate already kept the rows the registry's `free_marker` names (`keep`); the cooldowns view (`deployment_links`) still called them spent, the planner's probes
  (`provider_spent`) refused them (`rejected beam-free ... skipped: today's pace`), a free row with no marker was held, and the rule lived in three places. Now a window is
  `paid_only` when it measures money (`unit: usd`), or a share used (`percent`) of a budget with a dollar figure, on a billed account (not a free one: there a dollar window is the free
  tier's allowance), or when its registry meter says `paid_only: true|false`; a free band (`free_only`) is never one. `spent` and `spent_all` answer
  `(until, why, free_only, paid_only)`; `quota_state.scope` reads a record as `free`, `paid` or `all`, and `quota_state.holds` is the one rule: a `free_only` window holds the free rows,
  a `paid_only` window the priced and included ones (a free row stays: the vendor's own marker, a `:free` id, a row the planner wrote with `model_info.free`), any other window the account
  but the marked rows. A hold (a key at its limit, a model after a 429) holds a free row as before. The planner writes `model_info.free` only for a row of the vendor's own price zero:
  an included row of a flat-rate account is written at price zero as well and does move the subscription's window, so a price of zero alone is not read. The planner's line says what
  is taken out (`its priced and included models are in no lane`), and the journal line names the scope (`[its priced and included models; the free ones stay]`).
  `provider-state` adds `quota.spent_scope` (`free`, `paid`, `all`) beside `spent_until`, so the panel draws a provider's chips from the same rule.
  `tests/paid-window-free-rows.py`: which window is paid only, a spent money window (a pace hold, dollars) holds the priced and the included rows and not the free ones, a free band and a
  window of requests are as they were, a rate-limit hold still holds a free row, `deployment_links` and `provider_spent` agree with the filter, the planner's pool agrees (a row with a list
  price is not free, an included row is not free), the writer flags only the vendor's free rows.

## 2026-10-20 — the counters fail open, and it is tested

* **`quota_gate.holds_now`, `is_meter_label`: a counter that raises no longer takes the other books with it.** The account counter and the model throttle sit in the path of every request,
  but nothing tested what happens when a part of them is missing or broken. `tests/fail-open.py` breaks one thing at a time and runs the filter, the gate, the check as a call starts, `provider_of`
  and `keep`, the books `lane_wait` reads, `lane_wait.returns`, the success and failure events and the holds file: a `pool_limits` that raises (`caps`, `account_rpm`, `throttle`), a `call_meter` that
  raises (`blocked`, `reserve`, `start`, `holds`, `finished`, `sample`, `see`), `model_throttle` and `plan_limits` that raise, a policy that is a directory, not YAML, a list or missing, a learned-limits
  file that is a directory, not JSON or a list, each of the four modules missing, all four, and a fresh import of `quota_gate` where `call_meter`, `pool_limits` or `model_throttle` cannot be imported.
  The request passes in every case, and a key at its limit whose limit cannot be read is not held on a guess. It found one defect: a `call_meter` whose `holds` raised made `spent_now` raise (through
  `holds_now`), so `lane_wait` and the filter lost every other book (the spent allowances, the 429 holds) with it; the counter's holds are now a bonus that the rest stands without.

## 2026-10-20 — a call counted as it starts is found again when its event arrives

* **`quota_gate.deployment_pool`, `event_pool`: one derivation of a pool from a route.** `finished` took a call out of flight by the pool `_hold_from` built from the event, while the check
  that counted it built the pool from the deployment's route. Read on the gateway's LiteLLM 1.99.0 (a Router with mocked answers and a callback that kept its events): the event's `model` is
  the route without the provider prefix, so for `openai/openai/gpt-oss-120b` it is `openai/gpt-oss-120b`, which `_hold_from` took the generic `openai/` off again - `gpt-oss-120b` - and the flight
  entry stayed until `INFLIGHT_MAX` (10 min), so a model with a concurrency limit would have looked busy and been held for that long. The event is now read through the deployment it came from: by
  the id in `litellm_params.model_info` (every deployment the filter or the check has seen is remembered), else by `litellm_params.metadata.deployment`, the full route string of the config, through
  the same `deployment_pool`; `provider_of` uses it for the 429 holds too. The event's `api_key` is not used first (on the mocked run it was a placeholder; the deployment's is in `litellm_params`).
  `tests/flight-key.py` replays the event shapes read from LiteLLM for four routes, with the id known and with only the route; on the gateway's Router 3 calls of the generic route leave flight each time.

## 2026-10-20 — the counter acts in the filter: nothing is raised in the router's pre-call check, nothing waits in its slot

* **`quota_gate.meter_gate`, `call_meter.reserve`: the key's limit is enforced where the router can fall back without cooling anything.** The first version refused a call that slipped past
  the filter by raising `KeyRateHeld`, a `litellm.RateLimitError`, from `async_pre_call_check`, and waited up to 5 s there. Read on the installed LiteLLM 1.99.0: its
  `async_routing_strategy_pre_call_checks` answers a `RateLimitError` from a callback by `_set_cooldown_deployments` (the rig's `cooldown_time` is 60 s), and every exception raised there is
  logged as a failure that `deployment_callback_on_failure` counts toward `allowed_fails` (4; `RateLimitErrorAllowedFails` 12) together with the provider's own 429s; the wait ran inside
  the router's concurrency slot. Now the check as a call starts only counts it and never raises or waits. The filter, which the router awaits before it picks a deployment, takes the
  place for the call it lets through (`reserve`: the check and the place in one step, given back after 8 s if the call never starts) when every deployment left is on one key, and waits
  up to `KEY_RATE_WAIT_SECONDS` only when the key would leave the lane no deployment and the slot opens that soon. Run on the LiteLLM Router of the gateway (mocked answers): 14 simultaneous
  requests through two lanes on a key held to 10 a minute: 10 reach the key, 4 go to the next link, no deployment cools, no failure event. `KeyRateHeld` is gone. `tests/key-rpm-cap.py`.

## 2026-10-20 — a lane whose links are all on a used-up key waits for it; it does not get an immediate 429

* **`lane_wait.live_rows`: a hold of the account counter is never `far`, and when every link is far the lane waits.** The step-bound rule left out the links held for longer than the
  lane's step and raised `LaneOutOfQuota` at once when none was left. A key or a model held by the gateway's own counter ends within 61 s at an exact time, while the code head's
  box is 45 s, so a lane whose links were all on a used-up 10-a-minute key got an immediate 429 instead of a wait of about 55 s inside its roughly 220 s bound. Now only a hold after a
  provider's 429 (an end nobody knows) can be far, and only while another link remains; with every link far the lane waits for the earliest return inside its bound, else gets the
  429 that says when. `quota_gate.provider_of` and `keep` take the clock, so the walk reads the books at its own time. `tests/key-rpm-cap.py` and `tests/model-throttle.py` run `_walk_again`.

## 2026-10-20 — a `provider_rpm` that nobody declared key-scoped holds nothing

* **`pool_limits.scope`: only an explicit scope holds an account.** The account cap read `scope: key` whenever the policy gave the basket a `provider_rpm`. On the measured rig that
  would have capped six providers (`provider_rpm` 40, 40, 30, 20, 20 and 20 a minute) on every model and lane of their keys, none of which says whether it counts the figure per key
  or per model; only the one whose registry entry says `limits.rpm_scope: key` (its page: "per API key per 60 s") was ever measured over its limit. Now an account is held only by
  an explicit registry `limits.rpm_scope: key`, or by the operator's `key_scoped_providers` (the mirror of `per_model_providers`, which still outranks it); a `provider_rpm` alone is planning data
  (it divides the by-name groups' share) and holds nothing, as before. The planner's text says `lanes held at the account` only for those. `tests/key-rpm-cap.py` covers the six.

## 2026-10-20 — a model's own throttle is learned from its 429s (calls in flight, calls in the minute) and held, instead of being sent into the next one

* **`model_throttle`, `plan_limits.record_throttle`, `call_meter`, `quota_gate`.** Measured on one gateway (journal and spend log, 2026-10-19 15:50 to 2026-10-20 12:20 UTC):
  207 holds after a 429 on ONE model of an account that allows 40 a minute and peaked at 21 (206 of them 60 s), every one preceded by 10 or fewer of that model's calls in the prior
  60 s (median 3): a per-model throttle at the provider, not our rate. The lane's head answered 57% of requests and 41 of 41 answers of its fifth link came after about 134 s of
  waiting (step p95 141 s). Nothing recorded what the model was carrying when it refused. Now every 429 that names no limit of its own is recorded with the model's calls in flight
  and its calls in the last 60 s (the refused call included) on the model's row of `model-limits.json` (`throttle.samples`, at most 30, forgotten after 48 h, two 429s inside
  10 s one reading) with the load it was judged against (`throttle.load`).
* **The limit is read from the readings, as data, and kept only if the load confirms it.** From 5 readings the dimension the 429s agree on (the smaller relative spread of the quartiles;
  concurrency wins a tie) gives the limit at its lower quartile less the refused call; a reading below 2 says nothing about our rate (a model that refuses a lone call is down). Then the
  contrast: the gateway counts what the model carried each time a call was sent (`call_meter.load`), and a limit is real only when at least half of the calls sent above it were refused.
  Measured on the model above (spend log and journal, 24 h, 237 holds): of its calls sent with 3 or more in the minute about 1 in 10 was refused, 13% of those sent with one in flight,
  its 429s came in hours (2 and 0 holds in the two busiest hours, 212 and 285 attempts): the readings alone would have read 2 a minute and held 79% of the calls the model
  answered, so no limit is learned for it - its 429s are weather, not our rate - and the hold after each 429 stays the only answer. A model whose 429s are a limit is held like an account at
  its limit: it leaves the candidate lists while it carries that many calls in flight or was sent that many in the minute (a hold with the reason, `hold <KEY> <model>`), and a call that
  is waited for by the filter for 2 s once (a model at its concurrency), else the lane goes on to the next link. The limit is believed for 12 h after the last 429; then the model is tried again and the next 429 re-learns it from
  the readings kept. No constant for a named model. A call that never reported its end stops counting as in flight after 10 min.
* **`lane_wait` does not wait for a hold after a 429 that outlasts the lane's step while another link remains.** `step_bound` is the head group's tightest time-box (`model_info.adapt.box`), else timeout; such a link is left out of the wait (when every link is that far out the lane waits for the earliest return, as before). `tests/model-throttle.py` (a fake provider that refuses a third concurrent
  call: five 429s teach the limit, the next five bursts hold the third call in the gateway, no 429; a provider that refuses 15% of calls at any load: readings recorded, no limit, nothing held).

## 2026-10-20 — an account's per-minute limit holds across every lane that uses its key

* **`call_meter`, `pool_limits`, `quota_gate`: the calls started on each key are counted once, and a key at its limit leaves the candidate lists.** Measured on
  one gateway (spend log, 2026-10-19 20:54 to 2026-10-20 12:20 UTC): a key whose provider allows 10 requests a minute served six lanes (168, 104, 71, 66, 5 and 3
  calls) and reached 11 in a clock minute (twice) and 12 in a sliding 60 s, with no 429 yet. The planner printed `lanes uncapped` for such a provider, and LiteLLM's
  `rpm` counts each deployment on its own: five deployments on one key, each at 10, can send 50. Now `quota_gate.async_pre_call_check` counts each call as the
  router sends it and `async_filter_deployments` takes a key at its limit out of every lane's candidate list, as a hold `hold <KEY> *` with its reason that `lane_wait`
  reads as an exact return time, holding a place on the key for the call it lets through (see the entry on the filter below). The window is the provider's minute plus a second.
* **Where the figure comes from (`pool_limits.account_rpm`).** The smallest of the registry entry's `limits.rpm` when it says `limits.rpm_scope: key`, the policy's
  `provider_rpm` and a per-minute limit the provider's own 429s named on at least two models of the key (`plan_limits.key_minute_limit`: one model's own figure is not the account's), and only for a provider whose limit is one budget for the key:
  one in `per_model_providers`, or with `rpm_scope: model`, is not held at the account, and one of unknown scope is not capped from a figure nobody said was the account's.
  The registry's Hetzner entry now says `rpm_scope: key` (its page: "per API key per 60 s").
* **The holds file carries a `meter` section** (per key: `limit`, `calls` in the last minute, `peak` busiest minute of the day, `held` calls kept off the provider) and a
  hold row with the model `*` for a key at its limit; `deployment_links` (and so `model-cooldowns`) joins it to every deployment of the key. The planner prints per
  account how many lanes share the key and the busiest minute the counter saw (`account_counter_lines`). `tests/key-rpm-cap.py`.

## 2026-10-20 — room stickiness reads an answer from a weight-0 standby copy as a fall

* **`room_sticky`: an answer from a deployment whose `litellm_params.weight` is 0, inside a group that holds another that is not, is a fall.** The
  module's own account said a lane's weight-0 standby copy "is gone"; the planner writes one again where a head has a twin on another allowance
  (measured on one gateway: group `code` holds a `gemini/gemini-3.5-flash-lite` copy, `plan` an `openrouter/minimax/...` one, both at weight 0, and
  `review` the same `gemini` copy). The answer was matched to the group of the lane's chain it came from, so a standby's answer was the head
  answering and the pin never saw a fall, while the room's prompt cache was on the other model. The weight is read from the router's own deployment list
  (`router.get_model_list`, the same dicts that carry the model string); a group of nothing but weight-0 deployments has no standby. Falls that are all
  the copy's name no other group to move to: the pin stays, and they count together with a link's falls toward the move. `tests/room-sticky.py`.

## 2026-10-20 — the time-box is admitted on the share it cuts: calls with no first token by the cut, not calls that took long in total

* **`model-reliability` writes `_latency.deployments[route].ttft_over[cut]` and `ttft` beside `over[cut]`.** A time-box cuts a link only while it has
  produced nothing (`chain_deadline`: a stream that has started answering is never cut), but `over[cut]`, which `evidence.timebox` read as "the share
  the box cuts", counts calls whose TOTAL seconds took longer. Measured on one route over 4799 answers: 13.6% took over 50 s in total (651), and the
  `code` head's own TTFT over 50 s was one cut in 341 head attempts (p95 27 s, max 49.8 s); 22 of 24 calls over 60 s had a normal first token and then
  ran under 15 tokens a second. `ttft_over` counts calls whose `completionStartTime - startTime` took over each cut of the same grid (from the link's own
  start, `rig_link_start`, where chain_deadline stamped one; a call with no `completionStartTime` has its first token when it ends), `ttft` is its p50,
  p95 and max. Both columns are naive UTC, so the difference needs no zone; the window is UTC like every query on `startTime`.
* **`timebox` admits and reports from it.** The share is read from `ttft_over` when the file has it, else from `over` as before (`basis` in the box says which);
  the planner's text says `boxed at 45 s (TTFT over 45 s: 8%, step p95 55 s)`. A route's figures are still all its rows, whatever lane they came from:
  on the measured route 6.75% (330 of 4887) had no first token by 50 s over three days, against 13.6% in total and 0.3% on the `code` head alone, where
  the box is in force (`strong`, `condense` and `bulk-fb1` carry the rest). The step p95 of a boxed route is still the box plus a fall: a stream slow
  after its first token is not cut by any box. `docs/policy.md` says what a stall rule would need first (inter-chunk gaps in the spend log); none is added.
  `tests/ttft-latency.py`, `tests/model-plan-selection.py`.

## 2026-10-20 — a tool-call verdict is filed under the provider whose endpoint answered it, not the one a shared model prefix names

* **`provider_map.store_basket_of_params`, `tool_probe.store_key_of_params / store_key_served / deployment_for / deployment_params`.** Measured on one
  gateway: `bench-big.json` held a provider's tool-call results (the edit_file fixture 3/3, the 46k lane guard passed) under `opencode-go|Qwen3.8-27B` and
  `opencode-go|Qwen/Qwen3.8-27B`. Those routes are served by deployments at `inference.hetzner.com` (lanes `code-fb1`, `code-fb7`): the model string
  `openai/Qwen3.8-27B` carries the prefix twenty providers share, and the registry gives the bare prefix to one (`owns_bare_prefix`). So the route that
  earned the evidence had none under its own key and the one that never ran the fixture had it. The key now comes from the deployment's `api_base`
  matched against the registry; a shared prefix at an endpoint the registry does not list names nobody. Of the 31 deployments of that config that
  carry `openai/`, 27 were filed under the wrong provider (15 Hetzner, 6 LLM7, 6 Vercel); the other 4 are OpenCode Go's own.
* **The three writers read it.** `model-context-bench` takes its routes from the deployments (`routes_from_config`) and asks the gateway through a group
  of the deployment's own provider (`proxy_address(..., api_base=)`: two providers listing one string are not one deployment); `model-guard` files a lane's
  verdict by the deployment the config proves (`store_key_served`: the lane's own group and its links; a string two providers carry under that lane is not
  recorded, and the guard says so); `model-repair` files a dead head the same way.
* **`bench-key-migrate [--apply]` moves the misfiled rows once.** It moves the gateway's verdict fields (`tools_ok*`, `tools_guard_*`) of a record to
  the provider the endpoint proves, only where every deployment carrying the string names that one provider and none names the old one; what was
  asked of the provider's own endpoint (`tools_ok_direct`, `big_*`, `tools_sized_*`) stays; a verdict the proven provider already has is kept. Dry run by
  default, the file kept as `.bak-bench-key-migrate`. `tests/bench-key.py`.

## 2026-10-20 — the tool-call bench measures the routes a lane would take, not only the ones it already holds

* **`model-context-bench --candidates N` (with `--stale DAYS`, default 14; `--dry-run`).** Measured on one gateway: the nightly bench took its
  routes from the config alone (12 oldest of the lanes' own chains), so a model in no lane was never asked and never admitted - `lead` skipped a
  route "no measured or declared tool calls" that nothing had measured, one provider's own endpoint had answered 3/3 for three routes the planner
  still called unmeasured, and a verdict on an out-of-lane route 63 days old was never renewed. `modelplan.candidates` asks the planner's own
  gates (`eligible` for the room lanes, `lead_eligible` and the lead floor) which routes would stand in a lane with a tool call shown and have no
  current verdict; the bench takes the `N` best rated that pass the provider's pace and allowance (`spent_note`, `budget_gate`) and the paid
  switch, and says per route: measured, skipped with the reason, or not served. The rig's timer adds `--candidates 6`; core ships no timer for it.
* **A route the provider does not serve is dated and asked again after a back-off.** A 404/410, or a 400 that says there is no such model or no
  provider for it (`direct_attempt` now tags it before cutting the note: the words arrived after its 60th character), is filed as
  `not_served_when/_count/_note` (or read from `probe.json`'s verdict) and waits 2, 7, 21, 60 days with each consecutive finding; a verdict
  lifts it.
* **The planner counts a provider-direct tool call.** A route in no deployment cannot be asked through the gateway, so `tools_ok` can never be
  written for it. `tools_shown`, `lead_eligible` (which read only the catalogue's claim, whatever the message said) and `capability_carry` now
  take `tools_ok_direct` True where the gateway has no verdict; the gateway's verdict always outranks it and a direct failure bars nothing.

## 2026-10-20 — a provider's day starts where the provider says (`adapter.day_zone`), not at 00:00 UTC

* **`litellm/day_window.py`: one helper for the day an allowance is counted in.** Measured on one gateway the same day: the panel read «170 % of
  the daily quota» for a model its provider limits to 20 requests a day. The provider's day starts at midnight Pacific time (its documentation:
  «Requests per day (RPD) quotas reset at midnight Pacific time»), the gateway counted from 00:00 UTC; of the 34 calls counted today 13 were made
  between 00:00 UTC and Pacific midnight (the previous provider day), so the day held 21 answers (22 attempts), 110 %, and the planner and the
  parking tool had read a spent allowance while the provider still served. `day_window(provider, now)` gives `(start, end)` from the registry's
  `adapter.day_zone` (an IANA name, DST-safe: 23, 24 or 25 hours; absent = UTC, an unreadable zone = UTC); `adapter.day_zone_source` cites the page.
  Only the provider whose documentation names a zone has one; every other provider is the UTC day it was.
* **Every counter and reset reads it.** `model-daily-cap` (requests, tokens, outcomes per model in the model's provider's day; a parked model is
  dated by, and comes back with, the provider's date), `model-usage-json` (the allowance percent; rows gain `day_start`, `resets_at`, `day_zone`,
  `day_label`), `provider-state` (calls and failures today), `quota-watch` (counted windows start and reset at the provider's midnight;
  `quota_state.calendar_start/reset` take a zone), `quota_gate` (a per-day 429 holds until the provider's midnight; the fixed-offset fallback that
  named one provider is gone), `measured_rating` (its own call budget of the day). The owner's money ceiling (`paid_daily_usd`), the `paused:`
  dates, the probe budgets and the per-day reliability buckets stay UTC: they are the owner's day or our own pacing, not a provider's allowance.
* **A bound on `startTime` is naive UTC.** `quota-watch`'s three queries compared `startTime` with a bare `to_timestamp(N)`, which PostgreSQL reads
  in the session's zone (+03 on the measured gateway): its counted windows began three hours late. `day_window.since_sql` states the bound.

## 2026-10-19 — a route clearly worse by its rooms may lose the head inside the rating band (shadow first)

* **`outcome_rank` reaches across the 5-point rating band in one direction only.** Measured on one gateway the same day: `strong`, `review`,
  `reasoning` and `bulk` were headed by one route whose 9 rooms on `strong` merged none (the rest of the lane: 4 of 10). A route whose rooms
  are clearly worse than the rest of its lane (class 0: at least 8 rooms, the upper Wilson bound under the rest's rate) now sorts behind its peers
  inside the `TIE_WINDOW` band the head group is cut from, and `hold_head` releases such a live head after its dwell. A better class still
  never lifts a route over a higher rating, a rating outside the band always leads, and `shadow` (default) prints the heads it would change
  and moves nothing.

## 2026-10-19 — routes of equal rating are told apart by what their rooms achieved (shadow first)

* **`litellm/modelplan/outcome_rank.py`: the planner reads what a route's rooms came to.** Transport scores say a route answers; in one
  gateway's 30 days (106 rooms, 33 merged) the route that served most rooms of `code` served 35 of them and 10 merged, 8 were rotated
  off the lane, and nothing in the plan knew. A route is now judged against the rest of its lane (leave one out, Wilson interval, from 8
  rooms on) by `model-outcomes.json` (`since.lane_routes`: rooms, merged rooms, rooms rotated off) and, per model, by the first
  landed review round of each task (`route-verdicts.json`, carried beside it). The class (0, 1, 2) orders routes of EQUAL rating only,
  after the rating and before the prompt-cache class: it never lifts a route over a higher rating, never admits or refuses one, and a
  route with too few rooms keeps the middle class. Policy `outcome_rank`: `off`, `shadow` (default: `model-plan` prints the table and
  the head it would choose, no lane moves) or `apply`; see `docs/policy.md`.


## 2026-10-19 — a route whose tail is a small share of its calls may lead a lane at a time-box

* **The planner admits a route over the head bound as head when its link is cut at 45-60 s and the calls over the cut are a bounded share.**
  Measured in the spend log of one gateway, 7 days, the answering link's own seconds: the best-rated route for a lane answered 5,034 calls at p50
  7.8 s and p95 85 s, 12.9% of them over 45 s, so the 60 s head bound kept it off the head and a model rated 43.9 led. `modelplan.evidence.timebox`
  takes the shortest cut of 45/50/55/60 s that cuts at most `timebox_max_cut_share` (15%; policy or a lane's tier, 0 = off) of the route's calls, is
  over 4 x its p50, and leaves a step that falls (cut + 10 s) inside the bound: 45 s here, a step p95 of 49 s against 85 s. The head row is written
  with that `timeout` and `model_info.adapt.box`; `latency_plan` holds it there; `chain_deadline` stamps each cut on the answering row
  (`spend_logs_metadata.rig_box_cuts`, journal `box-cut:`) because a cut link leaves no failure row, and `model-reliability` counts the calls over each
  cut, the short and long output halves and the cuts (`_latency`). The proxy restarts once for the stamp (a callback is imported at start); the cut
  itself is read live. The tail of that route is mostly long generations (calls under 200 output tokens are over 60 s 2.6% of the time, of 1,500 and
  more 61%), so `timebox_min_stall_ratio` (default 0) lets a host ask for a stall only.
* **`lane_degraded` reads the lane's own floor.** It flagged a lane whose serving model was rated under a constant 55 while the plan admits a head by the
  lane's `min_quality` (derived 40.2 for the lane in question): a flag that contradicted the rule. `SERVED_MIN_RATING` is gone; `supply_audit` counts the
  pool at the floor.

## 2026-10-19 — a room stays on the model that holds its prompt cache

* **`litellm/room_sticky.py` pins a caller to the link of its lane that answered last, until that link fails.** Measured in the
  spend log of one gateway (litellm 1.99.0), 7 days, successful calls of the five room lanes: of 21,895 calls that followed another
  call of the same key, 3,970 (18%) were served by a different model - 72 with a failure row between the two, 1,448 by a fallback
  link, 2,450 by the lane's own group. The call after such a switch read 8-34 points less of its prompt from the provider's cache
  than the call after a call on the same model. The router chooses per request, and a head that hangs or answers 429 every other
  request sent every second request down the chain. Now the next request starts at the link that answered, with the rest
  of the chain behind it (also as its context-window and content-policy fallbacks); the pin moves after three falls among the last six
  answers, is released after 900 s on a fallback (the head is tried again), after 600 s unused and when a request that started at the
  pinned link failed altogether. It acts on keys named `room-*` (`ROOM_STICKY_CALLERS`, empty = off) and on lanes whose fallbacks are all
  their own `-fbN` links; see `install/hooks.env.example`.
  `litellm/lane_chain.py` is the chain reading `lane_wait` had inline. `litellm/room_switches.py` is the measurement: per lane, the
  calls that followed another model, with and without a failure before them, and the cache read after them (`usage.json`
  `room_switches`).

## 2026-09-13 — the report is version 2, and the first config spreads across providers

* **`/var/lib/model-watch/report.json` is `version 2`.** The number 1 had come to name two documents:
  this measurement, and an older copy of the same tool that ran beside its consumer rather than beside
  the gateway, whose key set was `always checked day deep fresh money problems quiet version written` -
  no `lanes`, no `gateway`, no `throttled`, no `slow`, no `pruned`, and two fields about an audience
  (`fresh`, `quiet`) that section 5 of [docs/contract.md](docs/contract.md) gives to the consumer. A
  consumer checking only the number could not tell them apart. Section 3c now describes the shape field
  by field, including what `lanes` contains, and says what the other document carried.
* **a spend read that failed threw away a finished measurement.** `model-watch` asks the proxy for
  `/model/info` a second time to fill the paid-ceiling section, after every lane has been called and
  before the report is written. The call was unguarded, so a proxy restarting underneath it - a repair
  pass writing a config, verifying it and restoring it - discarded the whole sweep. The spend section
  may fail on its own now; the guarded read at the top still exits 1, as section 4 requires.
* **`model-bootstrap` put every deployment on one provider and the agent lanes on a paid router.**
  Measured on a host with seven provider keys: 18 deployments, all on one aggregator, `reasoning` and
  `code` on its meta-routers, which answered `402 "This request requires more credits"` to the first
  real request. Three defects, all in that one file. The sort key had **no price term**, and `free` in
  the catalogue is a property of the *basket*, not the model - a meta-router's own claim is the sentinel
  `price_claimed: {"prompt": "-1"}`, "whatever the model I pick costs", which is not a price of zero;
  price leads the key now and anything unpriced is set aside while something claiming zero is available.
  The lane rotation shifted by one **row**, not one provider, so every fallback sat on its head's own
  provider; the pool is interleaved by basket before the lanes are cut, and a chain takes each step from
  a provider it has not used. And it read `tools_claimed or tools_ok` - `tools_ok` is a `bench.json` key
  that does not occur in the catalogue at all, and `tools_claimed` is written by two baskets of seven,
  so there were only ever two providers to choose between however well they were spread; the same claim
  under `tool_call` is read too. `configured()` now checks that a local ollama is listening before
  offering its models, a lane that had never once been reached before the `tool_call` fix.
* **`model-watch`'s `prune_dead` could remove the local floor, a keep-listed alias, or a chain's last
  link.** It dropped any alias failing two consecutive deep sweeps from every fallback chain that named
  it, with no exemption at all - the same defect a sibling rig found and fixed in its own copy of this
  tool (`model-prune` here already carried the three checks inline; only `prune_dead` was exposed).
  `lib/prune_guard.py` now answers "is this safe to remove" once, for both removers to share, and
  `prune_dead` asks it before dropping a link: never the local floor (`ollama`, `openai/local`,
  `hosted_vllm` in `litellm_params.model`), never anything in the quarantine `keep:` list, never a
  chain's last surviving route. Nothing removable exists in a fresh install, so this changes no live
  behaviour by itself - it closes the window before the first alias lands in that shape.
* **`tests/guard-state-machine.py` could not run from a fresh clone, and CI never tried.** It loaded
  `model-guard` from `/usr/local/bin` (only present after `install.sh`) and seeded its fixtures by copying
  `/etc/litellm/{providers,config}.yaml` (same problem); `checks.yml` compiled it and nothing more. It now
  loads the tool from this checkout and builds its own policy/config fixtures - matched to what
  `floors_of()`, `set_floor()`, `deny()` and `served_now()` actually parse, which is narrower than "valid
  YAML" (`deny()` splices on the literal text `"\ndeny:\n"`, which `policy/providers.example.yaml`'s
  `deny: {}` does not contain; `served_now()` requires the fallback list's `- model_name:` dash
  unindented, which `quickstart/litellm.config.yaml`'s hand-formatting is not - neither shipped example
  could stand in unmodified). Running it also surfaced two things static reading had not: `catalogue_key()`
  opens `/etc/litellm/model-catalog.json` as a second hardcoded live-host path the test now stubs around,
  and the test's own "nothing answers" fixture had drifted onto the read of `only_quota()` - a rate-limit
  detail on every lane, which is the one case the tool now deliberately does *not* lower the floor for -
  so its "dead" fixture no longer claims to be a 429. `checks.yml` runs it on every push and pull request.
* **A fresh install following its own example could not record its first automated deny.** `model-guard`,
  `model-refusals`, `model-daily-cap` and `litellm-unpin` all find `deny:` in the policy text and splice a
  new entry under it; `policy/providers.example.yaml` ships `deny: {}`, flow style, which none of the four
  could find. Confirmed directly, not just read: on a copy of the shipped example, `model-guard` and
  `model-daily-cap` printed a success line and wrote the file back **unchanged**, `model-refusals` was the
  one exception that already said so (`"the policy has no deny block"`), and `litellm-unpin` already
  printed its own miss. Worse, measured separately: `model-daily-cap` searched for the bare bytes
  `"deny:\n"` with no line-start anchor, which matched this file's own doc-comment line illustrating the
  fix (`"#   deny:\n"`) before it ever reached the real key - the entry landed spliced into `paid:`, a map
  of booleans, as a dict value, and the write still "succeeded". `lib/deny_anchor.py` now normalizes a
  flow-style `deny:` to block style and anchors on a real line start (`^deny:`) for all four to share, so a
  fresh install denies its first model on first use; verified by writing an entry to a copy of the shipped
  example with each of the four and confirming it lands under `deny:`, nowhere else, and the file still
  parses.

## 2026-09-10 — first published version

Carved out of a private tree that carried both this gateway and one person's infrastructure around it. What
was in that tree and is deliberately **not** here: a canvas, a Telegram bridge, an application host, a
hypervisor, a task-file workflow, an operational diary, and every address and container id belonging to
them. What travelled is the gateway, the policy, the catalogue and the watchdogs.

Four things were restructured on the way out rather than copied:

* **`model-watch` measures and writes; it does not notify.** It leaves
  `/var/lib/model-watch/report.json` (`version 1`, section 3c of [docs/contract.md](docs/contract.md)) and
  says nothing to anybody. Choosing a messenger is a deployment's opinion, and every deployment has a
  different one.
* **the same rule applied to the other five tools that had a notifier baked in.** `model-guard`,
  `model-refusals`, `model-repair`, `model-daily-cap`, `litellm-reload` and `litellm-snapshot` print what
  is worth saying - under systemd, the journal - and run `FREE_LLM_NOTIFY` with the text when a deployment
  names a command. Unset is a complete setup. `model-daily-cap` used to make that call outside a `try`, so
  on a host without the notifier the tool that removes models from the policy would raise
  `FileNotFoundError` right after changing it.
* **the policy ships as an example.** `policy/providers.example.yaml` has the same structure as a live one
  with illustrative baskets, capacities and limits. The real file lives at `/etc/litellm/providers.yaml` on
  the gateway host and is written by the watchdogs; nothing here overwrites it.
* **`model-score` takes a JavaScript runtime from configuration.** `SCORE_JS_SSH` and
  `SCORE_JS_CONTAINER`, with no defaults: with neither, and no local `node`, the `code` task is reported
  as unchecked rather than failed. Scoring a model zero because the harness is short a tool is a lie in
  the direction that matters most.

Two smaller corrections found while moving:

* `litellm.service` started `/root/.local/bin/litellm`, which only exists on a host where root ran the
  install. It now asks `command -v litellm`, and takes the port and bind address from `LITELLM_PORT` and
  `LITELLM_BIND` with the documented defaults.
* `model-daily-cap.timer` described itself as running every 20 minutes while its own
  `OnUnitActiveSec` said 30.
