---
id: rig-model-26-insufficient-balance-was-the-wrong-door
project: free-llm
source: measurement
severity: major
evidence:
  - "the owner's report, found verbatim in `/etc/litellm/providers-state.json` and nowhere else: `\"state\": \"failing\", \"last_error\": \"HTTP 401 - Insufficient balance. Manage your billing here: https://opencode.ai/wo\"` - truncated at 70 characters by `provider-state:229`"
  - "the full upstream body, fetched 2026-09-13: `{\"type\":\"error\",\"error\":{\"type\":\"CreditsError\",\"message\":\"Insufficient balance. Manage your billing here: https://opencode.ai/workspace/wrk_01KZSECV2G08XBDF7D29F55KYA/billing\"}}` - a `CreditsError`, from the pay-as-you-go wallet, not from the subscription"
  - "`journalctl -u litellm` holds **0** occurrences of `insufficient balance` across its whole retained range, 2026-08-03 to 2026-09-13 - LiteLLM never saw this error, so no caller was ever served it"
  - "the subscription the owner pays for, read the same minute: `GET /zen/go/v1/usage` -> `rolling {status: ok, percent: 0}`, `weekly {status: ok, percent: 36}`, `monthly {status: ok, percent: 0}`"
  - "one key, one body, one User-Agent, only the URL varies: `/zen/v1` + minimax-m3 -> `HTTP 401 - Insufficient balance`; `/zen/v1` + minimax-m3 + session header -> `HTTP 401 - Insufficient balance`; `/zen/go/v1` + minimax-m3 + session header -> `HTTP 200 answered: <think>The user is asking me to say...`"
  - "`providers-registry.json:374` carried `\"api_base\": \"https://opencode.ai/zen/v1\"` and is the **only** place in the rig that ever said `/zen/v1`; `model-plan:51`, `model-score:52`, `model-probe:79`, `model-catalog:327` and `opencode-usage:38` all hardcode `/zen/go/v1`"
  - "`/zen/v1` has been the registry's only value since the repo's first commit, `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…»), 2026-09-10 - it predates `rig-model-24` and is unrelated to it"
  - "`provider-state` probes only a provider whose `calls` is zero, and OpenCode's is structurally zero: it resells under the vendors' own names so the spend log holds `poolside/...` and `cohere/...` rows that never match the basket (`provider-state:325`) - so the wrong-door probe fired on every single run"
  - "the verdict that reached the planner: `model-plan:724` classes 401 as permanent, and `failing_providers()` returned `{'opencode-go': 'HTTP 401 - the key is refused'}` against 21 live deployments - `plan`, `code`, `review`, `reasoning`, `plan-paid`, `plan-fb1/2`, `plan-paid-fb3/5`, `reasoning-paid{,-cheap,-value}`, `review-paid` and the rest of those chains"
  - "it never fired only because `model-plan:2329` re-adds the basket on the very next line, `enabled |= paid_providers` - `journalctl` holds **0** occurrences of the `is refusing everything` line the planner would have printed"
  - "with the session header still missing the probe would have moved from a false 401 to a false 400: `minimax-m3 / kimi-k3 / glm-5.3-flash` each answer `HTTP 200` with `x-opencode-session` and `HTTP 400 - Request is missing x-opencode-session and cannot be routed efficiently` without it"
acceptance: "`provider-state` reports `opencode` as anything but `failing` on the live account; `failing_providers()` returns no entry for `opencode-go`; `llm-verify` shows no FAIL row; and the five opencode-headed lanes answer HTTP 200 with `x-litellm-attempted-fallbacks: 0`, proving the head served rather than the tail"
generated_by: measurement
---

# `Insufficient balance` was true, and about an account nobody uses

The subscription is paid and current. The key is fine. Nothing was ever wrong with either, and no caller
was ever served this error. The rig was knocking on the wrong door and faithfully reporting what that
door said.

`opencode.ai` serves two different products on one host:

| URL | product | state of this account |
|---|---|---|
| `https://opencode.ai/zen/go/v1` | the **Go subscription** | paid, current, 36% of the weekly window used |
| `https://opencode.ai/zen/v1` | the pay-as-you-go **Zen wallet** | never funded - balance zero |

Every tool in this rig calls the subscription. One file named the wallet:

```
providers-registry.json:374   "api_base": "https://opencode.ai/zen/v1",      <- the outlier
model-plan:51                 API_BASE = {"opencode-go": ".../zen/go/v1"}
model-score:52                (".../zen/go/v1/chat/completions", "OPENCODE_API_KEY")
model-probe:79                (".../zen/go/v1/chat/completions", "OPENCODE_API_KEY")
model-catalog:327             get(".../zen/go/v1/models", ...)
opencode-usage:38             BASE = ".../zen/go/v1/usage"
```

`provider-state.probe()` is the one prober that reads its URL from the registry instead of hardcoding it,
so it is the one that asked the wallet whether the subscription works. The wallet answered honestly:

```json
{"type":"error","error":{"type":"CreditsError",
 "message":"Insufficient balance. Manage your billing here: https://opencode.ai/workspace/wrk_.../billing"}}
```

`CreditsError` is the word that settles it. That is the wallet's error type, and the wallet is empty
because the owner buys a subscription instead - which is a choice, not a fault.

## Why it was invisible in the journal and loud in the status table

`journalctl -u litellm` holds **zero** occurrences of `insufficient balance` over its entire retained
range, 2026-08-03 to 2026-09-13. LiteLLM never made this call. The only writer was `provider-state`, into
its own file, where `provider-state` then prints it as a red row:

```
opencode       failing    key=yes   catalogue=37   0/0  HTTP 401 - Insufficient balance. Manage your ...
```

That row is the whole of what the owner saw, and it was wrong about a working account.

It was also not occasional. `provider-state` probes a provider only when its `calls` count is zero, and
OpenCode's count is structurally zero - it resells under the vendors' own names, so the spend log holds
`poolside/...` and `cohere/...` rows that never match the basket, and `provider-state:325` says so in a
comment. The probe therefore fired on **every** run, and `model-plan` runs `provider-state` on every
replan.

## The part that was armed and had not gone off

`model-plan` reads that file and treats 401 as a decision a person has to make:

```python
PERMANENT_PROVIDER = (("402", "payment required"), ("401", "the key is refused"), ...)
```

```
failing_providers() -> {"opencode-go": "HTTP 401 - the key is refused"}
```

"The key is refused" is false twice over: the key works, and the account is paid. That verdict was
pointed at 21 deployments, including the **heads** of `plan`, `code`, `review`, `reasoning` and
`plan-paid` - the lane `rig-model-24` had restored hours earlier.

It never fired because of the next line but one:

```python
enabled -= set(broken_providers)
paid_providers = {name for name, allowed in (pol.get("paid") or {}).items() if allowed}
enabled |= paid_providers          # opencode-go comes straight back
```

`paid.opencode-go` is `true`, so the basket was removed and immediately re-added. The journal confirms
the planner never once printed its own `is refusing everything` line: **0 occurrences**.

That mask is not a safety net, it is a coincidence. `opencode-usage` flips `paid.opencode-go` to `false`
whenever the purse passes its 85% ceiling - `rig-model-02` records it doing exactly that, at 92%. On that
day the mask goes away and the false 401 takes all 21 deployments with it, at the precise moment the rig
is already short of capacity. The fix removes the false verdict rather than relying on the accident that
was hiding it.

## Not `rig-model-24`

Same lane, unrelated cause, and this one is older. `rig-model-24` was a stale daily-limit deny plus a
local floor the container could not load; it touched no credential and no endpoint. This is the provider
behind that lane being *probed* at the wrong URL, and `/zen/v1` has been the registry's only value since
the repo's first commit, `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…») (2026-09-10). Nothing done last night caused it or could have.

## The fix, in two halves

Correcting the endpoint alone was not enough, and the second measurement is why. With the base fixed but
no session header, the same three models answer:

```
minimax-m3     session=NO   HTTP 400 - Request is missing x-opencode-session and cannot be routed efficiently
minimax-m3     session=yes  HTTP 200 <think>The user said "say ready" - this
kimi-k3        session=NO   HTTP 400 - ... missing x-opencode-session ...
kimi-k3        session=yes  HTTP 200
glm-5.3-flash  session=NO   HTTP 400 - ... missing x-opencode-session ...
glm-5.3-flash  session=yes  HTTP 200
```

A false 401 would have become a false 400 - still a red row, just wrong in a new way. Every other prober
already sends the header, and one of them carries the note that says why (`model-probe:124`: *"OpenCode Go
groups requests by session; ours were arriving without one."*). `provider-state` was the only one left
out, which is why it was the only one that called a paid account dead.

| file | change | backup |
|---|---|---|
| `/etc/litellm/providers-registry.json` | `opencode.api_base` `/zen/v1` -> `/zen/go/v1` | `.bak-insufficient-balance-is-the-wrong-door` (53676 b) |
| `devtools-stacks/litellm/providers-registry.json` | the same, the repo's copy | (as above) |
| `docs/providers-registry.json` | the same, the repo's second copy | (as above) |
| `/usr/local/bin/provider-state` | `probe()` sends `x-opencode-session`, keyed on `opencode.ai` in the URL, reading `/etc/litellm/opencode-session` - `model-probe:126`'s shape exactly | `.bak-insufficient-balance-is-the-wrong-door` (16174 b) |

Patch scripts, each idempotent, each refusing to install what it did not expect:
`rig/.insufficient-balance-is-the-wrong-door-registry.py` (parses the JSON before and after and refuses
if anything but that one URL moved; patches as text so a 53 kB hand-formatted file is not rewritten to
bury a one-line change) and `rig/.insufficient-balance-is-the-wrong-door-probe.py` (`ast.parse`s the
result and refuses if the set of functions the file defines changed). Both write through a temporary file,
`fsync`, `copymode`, `os.replace`. No key value was read, printed or written by either.

## Proof

`provider-state`, the same command that produced the owner's red row, run after the change:

```
opencode       working    key=yes   catalogue=37  155/9
```

and the verdict that reaches the planner, evaluated against the live state file:

```
failing_providers() -> {}
```

`llm-verify`, all 13 lanes, **no FAIL row**:

```
plan           plan                                  7.4s
plan-paid      plan-paid                             3.0s
reasoning      reasoning                             4.3s
review         review                                1.0s
bulk           bulk                                  6.4s
mistral        nvidia_nim/z-ai/glm-5.3-flash         7.0s
devstral       nvidia_nim/z-ai/glm-5.3-flash        11.7s
agent          nvidia_nim/z-ai/glm-5.3-flash         6.5s
fast           fast                                 13.7s
code           code                                  1.3s
gemini         nvidia_nim/z-ai/glm-5.3-flash         4.4s
vision         nvidia_nim/z-ai/glm-5.3-flash        12.6s
smart-reserve  smart-reserve                        87.0s
```

and real calls through the gateway at the five lanes the false verdict was aimed at:

```
plan-paid  HTTP 200   2.6s group=plan-paid retries=0 fallbacks=0
plan-paid  HTTP 200   1.8s group=plan-paid retries=0 fallbacks=0
plan       HTTP 200  16.0s group=plan      retries=0 fallbacks=0
code       HTTP 200   1.1s group=code      retries=0 fallbacks=0
review     HTTP 200   1.2s group=review    retries=0 fallbacks=0
reasoning  HTTP 200   5.2s group=reasoning retries=0 fallbacks=0
```

`attempted-fallbacks: 0` on every row: the head served, on the OpenCode subscription, not the tail.

Both patch scripts were run twice. The second run of each:

```
already applied: /etc/litellm/providers-registry.json already points at /zen/go/v1 - nothing to do
already applied: the probe already sends x-opencode-session - nothing to do
```

## Nothing for the owner to do at the provider

There is no billing action here. The subscription is current and the wallet is supposed to be empty. The
one thing worth knowing: if a future change ever does route real traffic at `/zen/v1`, it will cost money
per token instead of drawing on the subscription. The endpoint is now named correctly in the one file that
had it wrong, in all three copies.

## What is still owed

* ~~**`ox-alpha` is sending no session header in production.** It is a real deployment on
  `https://opencode.ai/zen/go/v1` with no `extra_headers`, and `journalctl` holds **51**
  `missing x-opencode-session` failures for it in three days. `model-plan:2137` applies `EXTRA_HEADERS`
  keyed on `item["provider"]`, and this model is catalogued under `stealth` (`providers.yaml:275`:
  `stealth/ox-alpha: the free window ended 2026-08-24`) while being served by OpenCode - so the header
  lookup misses. Not fixed here: `model-plan` was in use by two other agents tonight, and the right repair
  is to the provider label rather than to the generated config, which is rewritten on every replan.~~
  **Closed 2026-09-13** - `docs/TASKS/done/rig-model-29-a-header-decided-by-the-endpoint.md`. The first
  half held; the second half did not, and it is worth recording why. `providers.yaml:275` is a **deny
  rule**, not a label: `deny:` opens at line 164 and the next top-level key, `chain_depth:`, is at 362.
  There is no `stealth` provider anywhere - `PREFIX` has no such key, and `route_missing()` would have
  said so out loud - and `ox-alpha` is in no catalogue at all, so it has no `item["provider"]` to be
  wrong about. It is a **hand-written `model_list` entry**: `ours()` (`model-plan:2556`) matches only a
  plan alias or `<alias>-fbN`, so a replan keeps it verbatim and `as_entry()` - the only caller of
  `EXTRA_HEADERS` - has never run for it. So there was no label to correct, and re-keying the lookup
  inside `as_entry()` would not have reached this deployment either. The repair was to ask the **address**
  (`serving_headers(api_base)`) and to ask it in the one pass that sees every route into the config,
  beside `deployments_without_a_key` - whose docstring already named the three routes, of which a kept
  entry is the second. Proved: three calls at `HTTP 200` with `attempted-fallbacks: 0`, zero further
  `missing x-opencode-session`, `llm-verify` 13/13.
* **The registry's `api_base` is not checked against anything.** It disagreed with five hardcoded copies
  of the same URL for the life of the repo and nothing noticed, because nothing compares them. Either the
  hardcodes should read the registry, or something should assert they agree.
* **A 401 is trusted as a permanent provider verdict on the strength of one probe.** `PERMANENT_PROVIDER`
  turns a single refusal into "the key is refused" for an entire basket. When that probe is the only
  evidence - as it is for OpenCode, whose spend rows never match its basket - one wrong URL is enough to
  condemn 21 deployments. A permanent verdict should need more than one call, or should at least record
  which URL produced it.
