---
id: rig-model-14-three-deployments-have-no-key
project: free-llm
source: measurement
severity: major
evidence:
  - "2026-09-10, `/etc/litellm/.env` holds 15 names; `config.yaml` asks for 8 key names via `os.environ/`; seven are present and **`CLINE_API_KEY` is not**"
  - "it is asked for by three deployment lines, and they are not spare capacity: `plan`, `plan-fb1` and `plan-paid-fb1` - the head of a lane and that lane's first fallback"
  - "a deployment whose key is absent answers `500 ... Missing credentials`, so the `plan` lane's chain is one step shorter than the config says it is, and the first step of it is dead"
  - "found while verifying `rig-model-06`; the same `--check` pass also prints `the local model cannot call tools (qwen3:8b) - it is absent from this tier` four times, and ollama on the gateway does answer with a `qwen3` tag - so that message is about tier membership, not about a missing model, and is a separate question"
acceptance: "every `os.environ/` name in `config.yaml` is either present in `.env` or absent from the config, proven by a run that lists both sets and reports no difference; and the `plan` lane's chain is measured end to end with each step answering or being removed"
generated_by: measurement
---

# The `plan` lane's head asks for a key nobody has

`model-plan` writes a deployment for every model the catalogue believes in, and the catalogue believes in
cline. The key was never in `.env` - so three of the deployments it wrote can only fail, and two of them are
on the `plan` lane: the head and its first fallback.

This is quiet in a way that matters. A 500 from a missing credential is not a refusal the router learns
from the way it learns a 429; it is a deployment that costs a request, a retry and the fallback's latency
every time it is chosen. The lane still answers - the chain is long enough to hide it - and every answer is
slower than the config suggests.

## Two ways to close it, and they are not equal

1. **Get the key.** If a cline account exists, the key goes in `.env` (0600, on the gateway, never in the
   mirror) and the three deployments start working. This is the answer if the account exists.
2. **Unroute the provider.** `provider-apply` already has `unroute_provider()` for exactly this: a provider
   with no key should not be written into the config at all. This is the answer if it does not.

Whichever it is, the *mechanism* is the point: **`model-plan` should refuse to write a deployment whose key
name is not in the environment it will run in**, and say which one it skipped. A config that names a
credential nobody has is a config that lies about the fleet's capacity, and the planner is the one place
that can check cheaply - it already reads both files.

## Also worth one line

The catalogue's own record for cline should say `keyless: false` and be paused until a key exists, so the
next planning pass does not put it back. `provider-discover`'s `keyless: true` rows already carry this
distinction; this is the same field used the other way.

## Closed 2026-09-10

No cline account exists, so this closed the second way: the mechanism first, then the unroute.

### The half-applied patch, resolved

A predecessor's connection dropped mid-sentence on "now the Task 2 patch for `model-plan`", leaving
`/usr/local/bin/model-plan` modified at 01:03:40 with its state unknown. It was **complete**, and the
backup convention *had* been followed - under a slug nobody was looking for:

```
-rw-r--r-- 1 root root 127893 2026-09-10 01:03:40 /usr/local/bin/model-plan.bak-plan-refuses-a-key-nobody-has
-rw-r--r-- 1 root root  26631 2026-09-10 00:56:10 /usr/local/bin/model-health.bak-requests-by-purpose
-rw-r--r-- 1 root root  24773 2026-09-10 00:54:37 /etc/litellm/config.yaml.bak-liveness-one-voice

$ python3 -c "import ast,io; ast.parse(io.open('/usr/local/bin/model-plan').read())"
PARSE OK
```

`diff` against that backup showed one coherent change in three places, every symbol it uses already in
scope (`io` at :24, `CONFIG` at :34, `KEY_ENV` at :64, `load_yaml` at :108). Nothing needed reverting.

### The mechanism: the planner refuses a key nobody has

Three gates, and the third is the one that matters because it sees every route into the file - a chain the
planner built, an entry kept from the live config, and a head pinned in `providers.yaml`:

* `eligible()` denies a candidate whose provider reads an absent variable;
* `deployments_without_a_key()` is the last gate before the write, and it prunes the chain links too;
* `--check` reports the live file and exits non-zero.

Proven directly rather than by reading the diff (`rig/.plan-refuses-a-key-nobody-has-probe.py`):

```
KEY_ENV[cline_pass]                   = 'os.environ/CLINE_API_KEY'
env_names(): 15 name(s) read from /etc/litellm/.env
  CLINE_API_KEY present               = False
missing_key_for_provider('cline_pass')= 'CLINE_API_KEY'
missing_key_for_provider('google')    = ''

eligible(cline_pass  google/gemini-3.1-flash-lite ) = False  the key it reads, CLINE_API_KEY, is not in
                                                             /etc/litellm/.env - no request to it can succeed
deployments_without_a_key() dropped: ['plan']
  skipped plan  openai/google/gemini-3.1-flash-lite  - CLINE_API_KEY is not in /etc/litellm/.env
model_list left: 1 (gemini/gemini-3.1-flash-lite)
```

That last pair of lines is the point of the whole task: given a group holding both a dead cline deployment
and a live gemini one, the gate drops the dead one, keeps the twin, and **says which one it skipped**.

The scope is much wider than cline. The same gate refuses **916 catalogue models across 8 baskets** whose
key names are in no environment - the catalogue believed in all of them:

```
catalogue baskets the gate would refuse outright (their key name is absent):
  cline_pass        147 model(s) - reads CLINE_API_KEY
  deepinfra         187 model(s) - reads DEEPINFRA_API_KEY
  huggingface       139 model(s) - reads HUGGINGFACE_API_KEY
  kilo               27 model(s) - reads KILO_API_KEY
  novita            151 model(s) - reads NOVITA_API_KEY
  ollama_cloud       18 model(s) - reads OLLAMA_API_KEY
  vercel             62 model(s) - reads AI_GATEWAY_API_KEY
  zenmux            185 model(s) - reads ZENMUX_API_KEY
```

### A note on this file's evidence line: 8 names, or 7?

Both, and they are consistent. `config.yaml` names 8 via `os.environ/`; `LITELLM_MASTER_KEY` sits in
`general_settings`, not in `model_list`, so the deployment-scoped check counts 7. `.env` holds 15 names.
`CLINE_API_KEY` is the single absent one - the file's measurement was exact.

### The unroute, and a defect found on the way to it

`unroute_provider()` was the right function and it had a real bug, found by simulating it before running it
(`rig/.unroute-keeps-the-aliases-dryrun.py`). It filtered chain links against **deployment names only** -
but `model_group_alias` maps `plan-fb2 … plan-fb8`, `lane`, and the whole `code`/`review`/`reasoning`
fb-ladder onto their lane heads, and those names resolve perfectly well. It also only ever rewrote
`fallbacks`, leaving the other two chain lists untouched:

```
-- fallbacks: 141 row(s) now
   unroute_provider() as written would leave 78 row(s)
   alias-aware would leave                  92 row(s)
   rows the current code would DROP but that still resolve: 14
      {"plan": ["plan-fb1"]}
      {"plan-fb1": ["plan-fb2", "plan-fb3", "plan-fb4"]}
      {"code-fb1": ["code-fb2", "code-fb3", "code-fb4", "code-fb5"]}
      ... and the review / reasoning ladders
-- content_policy_fallbacks: 4 row(s) now
   unroute_provider() as written would leave 3 row(s)
   alias-aware would leave                  4 row(s)
   rows the current code would DROP but that still resolve: 4
-- context_window_fallbacks: 8 row(s) now
   links that point at nothing after removal: 1 ['plan-paid-fb1']
```

So taking cline out with the code as written would have deleted 14 working `fallbacks` rows - including
`{"plan": ["plan-fb1"]}`, the lane's own first hop - and all 4 `content_policy_fallbacks` rows, while
leaving a dead `plan-paid-fb1` in `context_window_fallbacks` that no pass cleans up. Patched by
`rig/.unroute-keeps-the-aliases.py`: an alias onto a live group counts as resolvable, and all three chain
kinds are rewritten. `model_group_alias` is left alone on purpose, the same choice
`deployments_without_a_key()` documents - a name it maps onto a live group still resolves, and that is what
keeps an older caller working.

Then the run itself, dry first against a copy with the reload stubbed, then for real
(`rig/.a-key-nobody-has-unroute-and-mark.py`):

```
a-key-nobody-has: keyless: false on 147 of 147 `cline_pass` row(s) (copy: model-catalog.json.bak-…)
a-key-nobody-has: paused `cline_pass` at line 151 (copy: providers.yaml.bak-a-key-nobody-has)
a-key-nobody-has: 3 deployment(s) read CLINE_API_KEY: plan, plan-fb1, plan-paid-fb1
a-key-nobody-has: unrouted 3 deployment(s): plan, plan-fb1, plan-paid-fb1
a-key-nobody-has: deployments 68 -> 65
a-key-nobody-has: fallbacks                  141 -> 92 row(s)
a-key-nobody-has: content_policy_fallbacks   4 -> 4 row(s)
a-key-nobody-has: context_window_fallbacks   8 -> 7 row(s)
a-key-nobody-has: chain links pointing at nothing afterwards: 0 []
```

The restart went through `/usr/local/bin/litellm-reload`, which `unroute_provider()` calls itself - the
only door. `active` at 02:16:19, `/health/readiness` 200, `status: healthy`, `db: connected`. Re-running
the script is a no-op on all three steps.

The catalogue mark is bookkeeping, not the guard, and the log says so: `keyless: true` was what
`provider-discover` wrote for a listing it could read without a key, which is the wrong value for a
provider whose deployments carry `api_key: os.environ/CLINE_API_KEY`. The pause carries **no**
`retry_after` on purpose - this is not a spent window a date reopens, and `paused_now()` keeps an entry
whose `retry_after` is empty. `providers.yaml` was patched as text by line index because it carries
comments `yaml.safe_dump` would delete.

### Acceptance, clause by clause

**"every `os.environ/` name in `config.yaml` is either present in `.env` or absent from the config, proven
by a run that lists both sets and reports no difference"** - `model-plan --check`, exit **0**:

```
  keys: 6 name(s) asked for by the config, 6 in /etc/litellm/.env, 0 missing
  every deployment reads a key that exists
  every tier has a head, and every deployment reads a key that exists; nothing was written
```

Before the unroute the same gate exited **1** and named all three:

```
  keys: 7 name(s) asked for by the config, 6 in /etc/litellm/.env, 1 missing
  [!!] plan-fb1       openai/google/gemini-3.1-flash-lite  reads CLINE_API_KEY, which is not in .env
  [!!] plan-paid-fb1  openai/google/gemini-3.6-flash       reads CLINE_API_KEY, which is not in .env
  [!!] plan           openai/google/gemini-3.1-flash-lite  reads CLINE_API_KEY, which is not in .env
  [!!] 3 deployment(s) read a key that is in no environment - `model-plan --apply --write` removes them
```

**"the `plan` lane's chain is measured end to end with each step answering or being removed"** - measured
by `rig/.plan-chain-end-to-end.py`, which had to be written because **`llm-verify` does not cover this
lane**: its `ALIASES` list holds 11 names and neither `plan` nor `plan-paid` is among them. That is part of
why three dead deployments sat on the lane's head unnoticed.

```
  lane             ANSWERS     2.4s  served=gemini/gemini-3.1-flash-lite   'ok'
  plan             ANSWERS     2.3s  served=gemini/gemini-3.1-flash-lite   'ok'
  plan-fb1         ANSWERS     2.5s  served=gemini/gemini-3.1-flash-lite   'ok'
  plan-fb2         ANSWERS     1.8s  served=gemini/gemini-3.1-flash-lite   'ok'
  plan-fb3         ANSWERS     2.2s  served=gemini/gemini-3.1-flash-lite   'ok'
  plan-fb4         ANSWERS     2.1s  served=gemini/gemini-3.1-flash-lite   'ok'
  plan-fb5         ANSWERS     2.8s  served=gemini/gemini-3.1-flash-lite   'ok'
  plan-fb6         ANSWERS     2.2s  served=gemini/gemini-3.1-flash-lite   'ok'
  plan-fb7         ANSWERS     2.8s  served=gemini/gemini-3.1-flash-lite   'ok'
  plan-fb8         ANSWERS     1.6s  served=gemini/gemini-3.1-flash-lite   'ok'
  plan-paid        ANSWERS     1.4s  served=gemini/gemini-3.6-flash        'ok'
  plan-paid-fb2    ANSWERS    23.5s  served=ollama/qwen3:8b               'Okay! How can I assist y'
  plan-fb-nim      HTTP 410     0.1s  Nvidia_nimException - 410 Gone
```

`plan-paid-fb1` is gone and no chain names it. Every step that remains answers except `plan-fb-nim`, which
is a **genuine orphan**: no chain row names it, it is not in `model_group_alias`, and nothing maps onto it,
so only a direct call by name reaches it. It is a separate defect from this one - see below.

And `llm-verify`, 11 aliases green, `code` at 1.1 s (it was 93.4 s at 00:08), exit 0:

```
reasoning 2.4s  review 0.5s  bulk 0.6s  mistral 3.7s  devstral 7.2s  agent 11.7s
fast 0.3s  code 1.1s  gemini 10.2s  vision 9.5s  smart-reserve 36.8s      real 1m24s
```

**The 500s stopped.** 38 rows of `500` across 11 lanes in the 24 h before the unroute; **0** since. Honest
caveat: only 1.5 h of light traffic has passed, so this is a clean signal rather than a proven rate.

### Found on the way, not fixed here

**Four orphaned deployments answer `410 Gone`.** `plan-fb-nim`, `reasoning-fb-nim`, `review-fb-nim` and
`code-fb-nim` all point at `nvidia_nim/minimaxai/minimax-m3`, and `providers.yaml:369` already denies that
model on NIM - *"on NIM 24-54 s per step or a timeout; the OpenRouter copy answers in 1-3 s"*. The deny is
in the policy and the deployments are still in the live config, which is the same drift `model-plan:2575`
documents for paused baskets. None of the four is routed, so it costs nothing today; the routed `minimax`
group answers 200 because it falls through to `nvidia_nim/poolside/laguna-xs-2.1`. It is a lie about
capacity rather than a live cost, and `model-prune` (daily 10:20) is the tool whose job it is. Left for its
own task rather than removed by hand here.
