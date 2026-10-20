---
id: rig-model-29-a-header-decided-by-the-endpoint
project: free-llm
source: measurement
severity: major
evidence:
  - "`journalctl -u litellm --since '3 days ago' | grep -c 'missing x-opencode-session'` -> **51** on 2026-09-13, every line `original_model_group=ox-alpha`; `ox-alpha` is named by no fallback row, so all 51 reached the caller as `400 BadRequestError` with nothing behind them"
  - "reproduced live before the fix: `POST /v1/chat/completions {model: ox-alpha}` through the gateway answered `HTTP 400 ... Error from provider (Console Go): Request is missing x-opencode-session and cannot be routed efficiently`"
  - "of the 22 deployments in `/etc/litellm/config.yaml` whose `api_base` is on `opencode.ai`, 21 carry `extra_headers: {x-opencode-session: ...}` and exactly one - `ox-alpha` - carries none"
  - "`ox-alpha` is in no catalogue: `/etc/litellm/model-catalog.json` (328 kb, `models` is a dict) has zero entries matching it, so `as_entry()` - the only caller of `EXTRA_HEADERS` - has never run for it and never could"
  - "`model-plan:2556` `ours()` matches only a plan alias or `<alias>-fbN`; `ox-alpha` is neither, so the hand-written entry is preserved verbatim on every replan and has no `item['provider']` to look up"
  - "`providers.yaml:275` `stealth/ox-alpha: the free window ended 2026-08-24` is inside the `deny:` block (`deny:` opens at 164, the next top-level key `chain_depth:` is at 362) - a deny rule, not a provider label; `PREFIX` has no `stealth` key, so nothing could ever have been generated under one"
  - "after the fix: three real calls to `ox-alpha` through the gateway answered `HTTP 200` with `x-litellm-attempted-fallbacks: 0` (`'4'`, `'Paris'`), and `journalctl` counts **0** `missing x-opencode-session` since 00:56:57 while the three-day total stayed frozen at 53 (51 + the 2 reproduction calls)"
  - "`llm-verify` after the fix: 13/13 lanes answered, exit 0, no FAIL row (5.6 2.0 1.3 1.1 3.5 7.5 13.5 2.5 8.2 1.5 3.9 8.3 13.1 s)"
acceptance: "a real call to `ox-alpha` through the gateway answers HTTP 200 with `attempted-fallbacks: 0`; `journalctl -u litellm` records no further `missing x-opencode-session`; `llm-verify` shows 13/13 with no new failure class; and a `model-plan` replan carries the header through rather than dropping it"
generated_by: measurement
---

# A header decided by the endpoint, not by the label

`ox-alpha` had been answering nothing but `400` for three days. It is served by
`https://opencode.ai/zen/go/v1`, which refuses any request without `x-opencode-session`, and it was the
only one of 22 OpenCode-served deployments in the config that sent no such header.

## The diagnosis in `rig-model-26` named the wrong cause

`rig-model-26` left this as owed and described it this way:

> `model-plan:2137` applies `EXTRA_HEADERS` keyed on `item["provider"]`, and this model is catalogued
> under `stealth` (`providers.yaml:275`: `stealth/ox-alpha: the free window ended 2026-08-24`) while being
> served by OpenCode - so the header lookup misses.

The first half is right. The second half is not, and it matters, because it points the repair at a label
that does not exist.

**`providers.yaml:275` is a deny rule, not a label.** `deny:` opens at line 164 and the next top-level key,
`chain_depth:`, is at 362; line 275 sits between them. `stealth/ox-alpha` is a pattern in the deny map,
written the way the other entries in that block are written, and it says the free window closed - not
"this model belongs to a provider called `stealth`".

**There is no `stealth` provider anywhere.** `PREFIX` has no `stealth` key, and `route_missing()`
(`model-plan:2099`) drops any candidate whose provider is not in `PREFIX` with a message. Nothing could
ever have been generated under that label.

**`ox-alpha` is in no catalogue at all.** `model-catalog.json` has zero entries matching it. It has no
`item["provider"]` because there is no `item`.

So neither of the two repairs the brief offered is available as stated:

| proposed | why it is not the repair |
|---|---|
| relabel `ox-alpha` from `stealth` to `opencode-go` | there is no label to relabel. Editing the deny rule would change what is denied, not what headers are sent |
| re-key `EXTRA_HEADERS.get(item["provider"])` on what serves the request | right idea, wrong place. `as_entry()` never runs for `ox-alpha`, so no change confined to it can reach this deployment |

## What `ox-alpha` actually is

A hand-written `model_list` entry that `model-plan` deliberately keeps. The predicate that decides what a
replan rewrites is `ours()` (`model-plan:2556`):

```python
def ours(alias):
    alias = str(alias or "")
    return alias in plan or bool(fb_pattern and fb_pattern.match(alias))
```

`ox-alpha` is not a plan alias and does not match `<alias>-fbN`, so `entries` keeps it untouched and it is
written back out on every pass. Its shape says the same thing - `timeout: 300`, `max_tokens: 16384`,
`rpm: 30`, a `model_info` with `max_output_tokens` and `supports_function_calling` - none of which
`as_entry()` produces (it writes `timeout: 120` and a `model_info` holding `max_input_tokens` alone).

The file's own docstring has said so since the beginning:

> Nothing else in the config is touched: model_list entries are left as they are, only the tier aliases and
> `router_settings.fallbacks` are rewritten.

A deployment that is kept rather than generated is invisible to every rule that reads a catalogue field.

## The repair, and why it is at this level

`EXTRA_HEADERS.get(item["provider"])` asks a question only a generated deployment can answer. **The address
in `api_base` is what actually decides which headers a request needs, and every deployment has one, however
it got into the config.** So the lookup moves onto the endpoint - and it moves to the one place that sees
every deployment rather than only the generated ones.

That place already exists and already states the principle. `deployments_without_a_key`
(`model-plan:1065`):

> The last gate before the file is written, and the only one that sees every route into `cfg`: a chain the
> planner built, an entry kept from the live config, and a head pinned in `providers.yaml`.

`ox-alpha` is the second of those three. The new pass is that function's companion and runs beside it.

Three edits to `/usr/local/bin/model-plan`:

| where | change |
|---|---|
| `model-plan:52-62` | `EXTRA_HEADERS = {"opencode-go": {...}}` becomes `SERVING_HEADERS = {"opencode.ai": ...}` plus `serving_headers(api_base)`, which resolves the host with `urllib.parse.urlsplit` and matches the domain or a subdomain of it |
| `as_entry()` | `EXTRA_HEADERS.get(item["provider"])` becomes `serving_headers(base)` - the base it has just set |
| the write path | `deployments_missing_serving_headers(cfg)` runs immediately before `deployments_without_a_key(cfg)` |

One implementation, used in both places, because the file's own rule is that two would diverge. The pass
fills a header that is absent or empty and never overrules one that carries a value.

This survives a replan by construction: the invariant is asserted on the finished `model_list`, so it holds
for an entry the planner wrote, an entry it kept, and an entry a future hand adds.

## What was measured

Before, on the live gateway:

```
journalctl -u litellm --since "3 days ago" | grep -c "missing x-opencode-session"    53
    (51 in the three days before this work; 2 more are the reproduction calls below)

POST /v1/chat/completions  {"model": "ox-alpha"}
  HTTP 400  1.0s
  litellm.BadRequestError: OpenAIException - Error from provider (Console Go):
  Request is missing x-opencode-session and cannot be routed efficiently.
  ...No fallback model group found for original model_group=ox-alpha

api_base on opencode.ai, by deployment:
  21 with extra_headers: [x-opencode-session]   plan, plan-fb1, plan-fb2, code, review, review-fb2,
                                                review-fb4, reasoning, reasoning-fb1, reasoning-fb3,
                                                reasoning-fb5, reasoning-paid, reasoning-paid-cheap,
                                                reasoning-paid-value, review-paid, plan-paid,
                                                plan-paid-fb3, plan-paid-fb5, bulk-fb1, fast-fb1, …
   1 with none                                  ox-alpha
```

The patch, run once:

```
   edited: the `urllib.parse` import
   edited: `serving_headers` in place of `EXTRA_HEADERS`
   edited: `as_entry` asking the address
   edited: the write-path pass
   ast.parse: ok (142406 bytes)
   backup: /usr/local/bin/model-plan.bak-a-header-decided-by-the-endpoint (139391 b)
Wrote /usr/local/bin/model-plan
   session id: present, 40 characters
   1 deployment(s) given the header their endpoint requires: ox-alpha (x-opencode-session)
   backup: /etc/litellm/config.yaml.bak-a-header-decided-by-the-endpoint (28923 b)
Wrote /etc/litellm/config.yaml
Proxy reload: ok
```

The live config changed by exactly two lines - `diff -u` against the backup, the session value masked here
and never printed by the script:

```
@@ -373,6 +373,8 @@
     rpm: 30
     input_cost_per_token: 0
     output_cost_per_token: 0
+    extra_headers:
+      x-opencode-session: <40 characters, present>
   model_info:
     max_input_tokens: 1048576
```

Run a second time:

```
already applied: /usr/local/bin/model-plan already decides headers by the endpoint - nothing to do
already applied: every deployment in /etc/litellm/config.yaml carries the headers its endpoint requires
Nothing to do.
```

After, three real calls through the gateway:

```
ox-alpha  HTTP 200  2.2s  attempted-fallbacks: 0   (max_tokens 16, all of it reasoning: content '')
ox-alpha  HTTP 200  0.6s  attempted-fallbacks: 0   "What is 2+2?"            -> '4'
ox-alpha  HTTP 200  1.4s  attempted-fallbacks: 0   "capital of France"       -> 'Paris'
```

`attempted-fallbacks: 0` on each: the deployment itself served, which is the only thing that proves the
header arrived - `ox-alpha` has no fallback group to hide behind.

The error class, before and after:

```
total, 3 days                       53      (frozen: 51 + the 2 reproduction calls)
since the fix (00:56:57)             0
```

`llm-verify`, whole sweep, exit 0:

```
plan 5.6s  plan-paid 2.0s  reasoning 1.3s  review 1.1s  bulk 3.5s  mistral 7.5s  devstral 13.5s
agent 2.5s  fast 8.2s  code 1.5s  gemini 3.9s  vision 8.3s  smart-reserve 13.1s        13/13, no FAIL
```

`model-plan --check` on the patched file: every tier has a head, 7 key names asked for and 7 present,
0 missing. `model-plan --apply` builds a proposal that still carries `ox-alpha`'s `extra_headers`, and the
new pass prints nothing, which is the correct idempotent result.

Every other `ERROR` in the journal since the fix belongs to a class that pre-dates it, by a wide margin:

```
ollama_chat/qwen3:8b "isn't mapped yet"      163 occurrences before the fix
Prisma DB reconnect failed                    69
"Only proxy admin can be used ..."           862
```

One `Invalid model name passed in model=ox-alpha` appears at 00:57:31 - a reproduction call that landed in
the window where the proxy was rebuilding its router from the rewritten config. It did not recur, and
`/v1/models` lists `ox-alpha` among 103.

## What this leaves

* **`model-plan` does not know it keeps entries it cannot reason about.** `ox-alpha` is the only
  hand-written deployment on a shared endpoint today, so the invariant above covers the fleet - but
  nothing says how many such entries exist or reports them. Every rule that reads a catalogue field is
  silently inapplicable to them, and this bug is what that looks like from outside.
* **The repo's mirror of the gateway tools is 267 lines behind the live `model-plan`,** across many tasks,
  and has been since the initial import (`b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») is the only commit that has ever touched it). Per this
  repo's convention the patch script is the committed artefact, so this task does not sync it either -
  but the drift is real and someone should decide whether the mirror is meant to track.
