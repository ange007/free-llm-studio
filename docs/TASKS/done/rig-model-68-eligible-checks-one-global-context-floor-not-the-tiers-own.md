---
id: rig-model-68-eligible-checks-one-global-context-floor-not-the-tiers-own
project: free-llm
source: measurement
severity: minor
depends_on:
  - rig-model-67-the-last-resort-in-a-fallback-chain-has-the-smallest-window
evidence:
  - "Read in full while closing rig-model-67: `eligible()` in `/usr/local/bin/model-plan` (line ~1318)
    rejects a candidate only against the single global `pol.get(\"min_context\", 0)` (`providers.yaml`'s
    `min_context: 25000`), the same number regardless of which lane is being built."
  - "`request_tokens_for(tier, pol)` (line ~1109) already exists and already supports a per-tier override
    (`tier.get(\"request_tokens\")`, used today by `fast`/`bulk` at 6000) - but only `over_request_cap()`
    and `size_evidence_applies()` read it. `eligible()`'s own context check does not call it."
  - "Net effect, confirmed while fixing rig-model-67: a model with a 32000-token window (`codestral-latest`
    via llm7) is `eligible()` for `reasoning`/`code`/`plan`/`review`/`plan-paid` - lanes whose real traffic
    runs to this profile's 70000-token condensation threshold - purely because 32000 clears the *global*
    25000 floor. Denying that one model by name (rig-model-67's fix) closes today's instance; it does not
    stop a different small-window model from being picked for the same lanes on a future re-plan."
acceptance: "eligible()'s context check reads request_tokens_for(tier, pol) (or an equivalent per-tier
  floor) instead of the bare global min_context, proven by: (1) a re-plan where a model whose context
  clears the global floor but not a size-sensitive tier's own requirement is excluded from that tier and
  still eligible for fast/bulk, and (2) a re-plan of fast/bulk with codestral-latest still able to be
  picked there (its 32000 context comfortably clears their 6000 request_tokens) - so the fix narrows
  eligibility, it does not additionally exclude a model the size-insensitive lanes still need."
generated_by: measurement
---

# One global floor decides eligibility; the tier-aware number next to it is read by everything except it

`min_context: 25000` in `providers.yaml` is the only context check `eligible()` performs, and every lane
shares it. `request_tokens_for()` already knows better - it is what `over_request_cap()` and
`size_evidence_applies()` use to tell a 6000-token tier (`fast`, `bulk`) apart from one whose requests run
into the tens of thousands (`code`, `plan`, `review`, `reasoning`) - but `eligible()`'s own context gate
was never wired to it. So the one function whose entire job is "can this model hold a request from this
tier" answers a question about the *global* floor instead, and a model that clears 25000 but not (say)
40000 can still lead or fall back into a lane it cannot actually serve.

`rig-model-67` hit exactly this with `codestral-latest` (context 32000) landing in `reasoning`'s tail and
failing a completely ordinary 34411-token request. That task's fix was a `deny` entry naming that one
model for the five affected lanes - correct and verifiable today, but it treats the symptom: nothing stops
the next small-window model the catalogue turns up from being picked for the same lanes tomorrow, since
`eligible()` still only checks the global number.

## What to check before fixing

Read every caller of `eligible()` and confirm none of them relies on the current global-only behaviour on
purpose (e.g. a lane that intentionally wants the loose floor for some other reason). Read
`request_tokens_for()`'s existing per-tier override path once more - the fix is likely a one-line change
(`item["context"] < request_tokens_for(tier, pol)` in place of `item["context"] < pol.get("min_context",
0)`), but "likely" is not "measured": verify it against a real re-plan of a lane with a real
`request_tokens` override (`fast`/`bulk`, 6000) and a lane without one (which then falls back to the
global 25000, unchanged), so a tier that never asked for a stricter floor does not silently lose
candidates it depended on. Confirm live, on a real `model-plan --apply --write`, before considering it
closed - the same discipline `rig-model-67` and `rig-model-54` used.

## Closed - 2026-09-14

### What the reading found before anything was changed

`request_tokens_for(tier, pol)` (line 1109) is three lines long, and the last one is the part the task
description does not say out loud:

```python
def request_tokens_for(tier, pol):
    if isinstance(tier, dict) and tier.get("request_tokens"):
        return int(tier["request_tokens"])
    return int(pol.get("min_context") or 0)
```

It **falls back to `min_context`**. Only `fast` and `bulk` carried a `request_tokens` (6000); the five
size-sensitive lanes carried none. So the one-line change the task called "likely" is, on its own:

* a **no-op** for `code`/`review`/`reasoning`/`plan`/`plan-paid` - they would still be judged at 25000,
  and `codestral-latest` at 32000 would still clear it;
* a **loosening** for `fast`/`bulk` - 6000 in place of 25000.

"Likely" was not "measured", exactly as the task warned, and in the opposite direction to the one
expected: the code change alone fixes nothing until the size-sensitive lanes say what their size is.
The fix is therefore two halves - the line in `eligible()`, and a `request_tokens` in `providers.yaml`
for the lanes that have one.

### Every caller of `eligible()`, read

| line | caller | depends on the loose global floor? |
|---|---|---|
| 1421 | `volume_reserve()` | **yes, invertedly - and it needed its own fix** |
| 1637 | `chain_for()` | no; this is the ordinary candidate pool |
| 2632 | `main()`, the "N models pass the conditions" header | no; a count of the same pool |
| 2827 | the `pin_head` gate | no; stricter is the stated intent ("a pin may reorder; it may not admit") |

`volume_reserve()` is the one that matters and it is not obvious. It reads `eligible()` **inverted** -

```python
if eligible(m, tier, pol, name):
    continue                       # already past the threshold - an ordinary candidate, not a reserve
if (m.get("context") or 0) < pol.get("min_context", 0):
    continue
```

- because a reserve is by definition chosen from the models that did *not* pass, and then applies its
own global context floor. Tightening `eligible()` alone would have handed every newly context-rejected
model straight to the reserve path for `code`, `review` and `reasoning` (exactly `volume_reserve.tiers`
in the policy), where the 25000 floor would have waved a 32000-context model through. Both floors moved
together. That is the second line in the patch, and it is why the "read every caller" instruction was
not ceremony.

Also checked: the local floor model is `qwen3:4b` at **262144** context, so no lane loses its ollama
backstop to the new floor. `size_evidence_applies()` is unaffected (its test is `>= 20000`; both 25000
and 70000 pass). `over_request_cap()` *is* affected, deliberately - see the side effect below.

### Changed

`rig/.rig-model-68-tier-context-floor.py` - idempotent, `ast.parse` before install, `os.chmod` before
`os.replace`, backups at `/usr/local/bin/model-plan.bak-rig-model-68` and
`/etc/litellm/providers.yaml.bak-rig-model-68` (modes preserved: 755 and 644). Rehearsed first on copies
in `/tmp/rm68` driven by `LITELLM_POLICY=`, so nothing was written to the gateway until the outcome was
already known.

1. `/usr/local/bin/model-plan`, `eligible()` line 1318 and `volume_reserve()` line 1423:
   `pol.get("min_context", 0)` -> `request_tokens_for(tier, pol)`.
2. `/etc/litellm/providers.yaml`: `request_tokens: 70000` on `plan`, `code`, `review`, `reasoning`,
   `plan-paid`. 70000 is not a percentile someone picked - it is the agent profile's configured
   condenser `max_tokens`, the ceiling rooms are actually held at, and it sits between the p75 and the
   p90 of every one of these five lanes' measured traffic (rig-canvas-40, 15 415 real work calls:
   `code` p75 70 402 / p90 79 115, `review` 65 525 / 83 962, `plan` 57 436 / 85 340,
   `reasoning` 53 620 / 59 161).
3. `/etc/litellm/providers.yaml`: `rig-model-67`'s by-name `deny: codestral-latest` removed - see below.

Mirror `devtools-stacks/litellm/{model-plan,providers.yaml,config.yaml}` re-pulled from 104 and
md5-identical to live (`6377e815…`, `ef1bd605…`, `8fe869cc…`), which is the step `rig-model-67` missed.

### Proof 1 - a model that clears the global floor is excluded from the lanes whose own floor it misses

From the run's own installed files, after `model-plan --apply --write` (03:28 EEST), with the
`rig-model-67` deny gone so nothing but the structure is doing the work:

```
global min_context: 25000

codestral-latest (llm7)  context 32000  clears the global floor of 25000
   bulk       floor   6000  eligible=True
   code       floor  70000  eligible=False context 32000 < this lane's 70000
   fast       floor   6000  eligible=True
   plan       floor  70000  eligible=False context 32000 < this lane's 70000
   plan-paid  floor  70000  eligible=False context 32000 < this lane's 70000
   reasoning  floor  70000  eligible=False context 32000 < this lane's 70000
   review     floor  70000  eligible=False context 32000 < this lane's 70000
```

The plan's own stdout cannot say this: the context gate returns `False` without setting
`denied_reason`, and the "skipped" list at line 2676 only prints models a *policy* rule `denied()`. So
`--prove` asks the installed `eligible()` directly, against the installed policy and the installed
catalogue - the same three files the write used.

At lane level, in the same `--apply --write` output, no llm7 route survives in any of the five lanes,
and `code`'s head moved off one:

```
== code  (quality, minimum quality 60, 26 models pass the conditions)      [was 27]
   primary  z-ai/glm-5.3-flash   nim   score 0.81 | agentic 73% bench 65% ... reliab 97%d free
```

against the unpatched gateway six minutes earlier:

```
== code  (quality, minimum quality 60, 27 models pass the conditions)
   code: nim already leads another lane, so llm7 leads here instead
   primary  minimax-m2.7   llm7   score 0.19 | overall 14% bench - speed - limit 34% ...
```

### Proof 2 - `fast`/`bulk` still pick it, and gained a candidate rather than losing one

Pool sizes across the change: `reasoning`/`review`/`code` 27 -> **26**, `plan` 41 -> **40**,
`plan-paid` 13 -> 13, and `fast`/`bulk` 65 -> **66**. The size-insensitive lanes were not starved; their
floor dropped from the global 25000 to their own 6000, which is what `request_tokens: 6000` always
meant, and they picked up `gemini-2.5-pro-preview-tts` for it.

`codestral-latest` is still eligible for both (`eligible=True` above) and both lanes took it as far as a
live verification call in the `--apply --write` run - the only thing that kept it out of today's config
is llm7's own daily quota, which is a fact about llm7 this evening and not about the gate:

```
== bulk  (throughput, minimum quality 35, 66 models pass the conditions)
   rejected codestral-latest    llm7   HTTP 429 {"error":{"message":"Daily token quota exceeded. Re

== fast  (speed, minimum quality 30, 66 models pass the conditions)
   rejected codestral-latest    llm7   HTTP 429 {"error":{"message":"Daily token quota exceeded. Re
   fallback 3 minimax-m2.7   llm7   score 0.46 | overall 65% ... limit 32% ... free
```

`fast` keeps llm7's *other* model at fallback 3, so the provider was narrowed out of the big lanes only,
never out of the gateway.

### `rig-model-67`'s deny entry: removed, not kept

Removed. Belt-and-braces was the other defensible answer, and it was rejected for one reason: a
redundant by-name deny **hides whether the structural gate works**. If `eligible()` ever regressed, the
deny would keep `codestral-latest` out and nothing would show that the general fix had stopped working -
the next small-window model would land in `reasoning`'s tail and the deny would be read as proof the
class of bug was handled. A by-name entry in a hand-edited file also never expires, and this one states
a number (`context 32000`) the catalogue can change under it. The structural gate carries the same fact
and re-derives it every pass.

The removal is itself measured: the pools, chains and `--prove` verdicts above all come from a policy
with the deny **absent**, and are identical to the same re-plan run with the deny still present
(26/26/40/26/66/66/13 either way) - which is the demonstration that it had become redundant rather than
load-bearing. `codestral-2508`'s separate deny ("prose at agent request size") and the
`agent_unfit: codestral` entry were left alone: they say something about the model's behaviour that a
context floor does not.

### Side effect, recorded rather than discovered later

`request_tokens_for()` also feeds `over_request_cap()`, so raising these five lanes to 70000 makes
llm7's `provider_request_cap: 30000` bite there: **every** llm7 model, not only small-window ones, is now
out of the big lanes. That is correct - llm7 refuses a 30000+ token request whatever model is behind it,
and these lanes send 40-80k - and it is the mechanism that moved `code`'s head off `minimax-m2.7`
(overall 14%, tool calls never measured) onto `z-ai/glm-5.3-flash` (agentic 73%, tool calls 100%). It
cost one candidate per big lane; no lane lost its head, its tail or its volume reserve. `groq` (cap
13000) and Google's `gemma` (6000) were already excluded at 25000 and are unchanged.

`plan`'s head also moved, `inclusionai/ling-3.0-flash-vl:free` -> `z-ai/glm-5.3-flash`, downstream of
the same llm7 removal reordering the smart-first pass. Both `vl:free` and `fin:free` remain in the pool.

### Gateway health after the re-plan

`model-plan --apply --write` exited 0, wrote `/etc/litellm/config.yaml` "in one step" with the previous
copy at `config.yaml.bak-plan`, and reported `Proxy restart: ok`. `litellm.service` is `active` since
`Mon 2026-09-14 03:28:58 EEST`, `/health/liveliness` answers `HTTP 200`, and `llm-verify` resolves every
alias with a real call:

```
plan 4.4s   plan-paid 6.8s   reasoning 1.2s   review 1.5s   bulk 4.6s
agent 1.6s  fast 0.4s        code 7.7s        smart-reserve 38.2s
mistral 18.8s  devstral 10.9s  gemini 5.8s  vision 3.7s
```

Re-running the patch script is a no-op (`already patched` / `already absent` on every item), so
`model-autoroute`'s timer re-planning against these files changes nothing further.
