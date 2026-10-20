---
id: rig-model-24-plan-paid-answered-500
project: free-llm
source: measurement
severity: major
evidence:
  - "2026-09-12, LXC 104: `llm-verify` green on 12 of 13 lanes and `plan-paid      FAIL   5.2s  HTTP Error 500: Internal Server Error` - the one red row, as `rig-model-21` flagged and left"
  - "the upstream error LiteLLM was relaying: `litellm.APIConnectionError: OllamaException - {\"error\":\"model requires more system memory (5.5 GiB) than is available (4.1 GiB)\"}No fallback model group found for original model_group=plan-paid`"
  - "`plan-paid` held **one** deployment, `ollama/qwen3:8b`, and **no** `fallbacks` row at all - a single-model group with nothing behind it, so the load failure was the answer"
  - "reproduced straight at ollama, twice, with no LiteLLM in the path: `curl localhost:11434/api/chat -d '{\"model\":\"qwen3:8b\",...}'` -> `{\"error\":\"model requires more system memory (5.5 GiB) than is available (4.5 GiB)\"}` after 62 s, on a container with `Mem: 6000 total / 3629 available`"
  - "`local_floor: qwen3:8b` (providers.yaml:133) is `model-plan`'s last resort when a tier has no cloud candidate left (`model-plan:1623`) - so the floor of every tier was a model this box cannot load"
  - "why `plan-paid` had no cloud candidate: `gemini-3.8-flash`, `gemini-3.6-flash` and `gemini-3.5-flash` each carry an auto deny scoped `tiers: [code, review, reasoning, plan, fast, bulk, plan-paid]`, dated 2026-09-11 and 2026-09-10, and all three answer right now - `google:gemini-3.6-flash ok 1874 ms`, `google:gemini-3.5-flash ok 938 ms`, `google:gemini-3.8-flash ok 2436 ms`"
  - "the denies never lifted because `model-daily-cap`'s `current_blocks()` reads a format `add_block()` stopped writing: run against the live policy it returns `{}`, while a regex matching the file finds 8 dated blocks, the oldest from 2026-09-08"
  - "the same empty dict is `blocked_now` / `blocked_already` / `probe_primaries`'s `blocked`, so every pass appended a copy of a rule already present: **93 deny blocks for 34 distinct names** in a 778-line policy, 63 of them carrying `# auto: daily limit` - 28 copies of `gemini-3.5-flash`, 22 of `gemini-3.6-flash`, 5 each of `moonshotai/kimi-k3` and `google/gemma-4-26b-a4b-it:free`"
acceptance: "the `plan-paid` lane answers HTTP 200 through `llm-verify` with no lane regressed; `model-daily-cap` run against the live policy reports the dated denies it restored instead of `Nobody exhausted a daily allowance`; `local_floor` names a model this container can load, proven by a direct ollama call; and the journal carries no `model_group=plan-paid` exception after the change"
generated_by: measurement
---

# `plan-paid` answered 500 because a guard could not read its own handwriting

`rig-model-21` left this one row red on purpose and wrote it down as owed. It is not a missing paid
account, and nothing here needed a credential: `plan-paid` is served by the `opencode-go` subscription and
that key has been in `.env` the whole time. The lane was empty because a daily-limit deny from two days ago
was never lifted, and it answered 500 rather than slowly because the thing it fell through to is a model
this container cannot load.

## The chain, from the 500 backwards

```
llm-verify                plan-paid  FAIL  5.2s  HTTP Error 500
  └─ litellm.APIConnectionError: OllamaException -
       {"error":"model requires more system memory (5.5 GiB) than is available (4.1 GiB)"}
       No fallback model group found for original model_group=plan-paid
        └─ plan-paid held one deployment, ollama/qwen3:8b, and no fallbacks row
            └─ model-plan had no cloud candidate for the tier and used `local_floor`
                └─ every Gemini candidate was denied for tier plan-paid, dated 2026-09-10/11
                    └─ model-daily-cap never lifts a dated deny, because it cannot find one
```

Each step was measured rather than inferred, and the two that are defects are fixed here. The rest is the
planner behaving exactly as designed on bad input.

## A. The guard reads a format it stopped writing

`model-daily-cap` writes a dated deny with `add_block()` and lifts it the next day in `main()`:

```python
for model, day in current_blocks(policy_text).items():
    if day != today:
        policy_text, dropped = drop_block(policy_text, model)
```

`add_block()` puts the date in a **quoted scalar**, and its own comment says why:

```python
# A quoted scalar, not a comment: `reason: # auto: …` parses to null, and every reader then
# printed "forbidden by the policy" instead of the evidence.
"    reason: \"daily limit (%s), spent %d of %d\"\n"
```

`current_blocks()` was never moved with it. It still looks for the null-parsing comment form:

```python
pattern = r"\n  (\S+?):\n(?:\s+#[^\n]*\n)*\s+reason: %s \(([0-9-]+)\)[^\n]*\n" % MARK
```

Against the live policy, run side by side:

```
current_blocks() as installed -> {}
a regex that matches the file -> {'gemini-3.8-flash': '2026-09-11', 'gemini-3.6-flash': '2026-09-10',
                                  'gemini-3.5-flash': '2026-09-10', 'gemini-3.5-flash-lite': '2026-09-09',
                                  'moonshotai/kimi-k3': '2026-09-08', 'reasoning-fb1': '2026-09-08',
                                  'google/gemma-4-26b-a4b-it:free': '2026-09-08',
                                  'gemini-3.7-flash': '2026-09-08'}
```

An empty dict is a loop that never runs, so **no dated deny has ever lifted by itself**. That the file is
full of them is not the only damage: `blocked_now`, `blocked_already` and `probe_primaries`'s `blocked` are
built from the same call, so every pass re-parked a model it had already parked and appended another copy
of the rule. The policy carried **93 deny blocks for 34 distinct names** in 778 lines - 63 of them written
by this tool, 28 copies of `gemini-3.5-flash`, 22 of `gemini-3.6-flash`, 5 each of `moonshotai/kimi-k3` and
`google/gemma-4-26b-a4b-it:free` - and `probe_primaries` spent a live request re-probing models it had
already denied.

There is a fossil of the workaround in the repo: `rig/.lift-429-denies.py` lifted three of these by hand on
2026-09-08. One of them, `google/gemma-4-26b-a4b-it:free`, was back in the file and still dated 2026-09-08
when this was measured - re-added by a pass that could not see it was already there, and then never lifted.

The denies are real measurements, and they were right on the day they were written - Google's free tier is
20 requests a day per model. They were simply never allowed to expire. All three answer now:

```
google:gemini-3.6-flash  ok 1874 ms  «Ready»
google:gemini-3.5-flash  ok  938 ms  «ready»
google:gemini-3.8-flash  ok 2436 ms  «Ready»
```

### The fix

`current_blocks()` now reads both forms - the quoted scalar `add_block()` writes, and the old comment form
so an older policy file still parses - and the **newest** date wins, because a model parked days ago and
parked again today must not be restored by the stale copy while `drop_block()` removes every copy at once.

`rig/.plan-paid-five-hundred-dailycap.py`. It refuses to install unless it finds the exact function it
expects, `ast.parse`s the result, and then **executes the patched module against the live policy** and
refuses to write if the new `current_blocks()` still finds nothing - a regex that parses is not a regex
that matches.

## B. The floor is a model this box cannot load

`local_floor` is what `model-plan` writes when a tier has no cloud candidate left. It is therefore the one
deployment that must never fail, and it was `qwen3:8b`: 5.23 GB on disk, 5.5 GiB resident, on a container
with 6 GB in total. Reproduced with no LiteLLM in the path, twice:

```
$ free -m
               total        used        free      shared  buff/cache   available
Mem:            6000        2370        1079          24        2574        3629

$ curl -s localhost:11434/api/chat -d '{"model":"qwen3:8b","messages":[...],"stream":false}'
{"error":"model requires more system memory (5.5 GiB) than is available (4.5 GiB)"}
real    1m2.495s
```

Not a transient: the box has never had 5.5 GiB free while serving. `qwen3:4b` is already pulled, is 2.5 GB,
and answers:

```
{"model":"qwen3:4b","done_reason":"length","total_duration":8019814188,"load_duration":4262540078}
```

8.0 s with a 4.3 s cold load. `plan-paid` is not in `require_tool_calls` (that list is code, review,
reasoning, plan), so this floor is not asked to call tools - which is just as well, since `model-plan:1694`
already records that qwen3:8b "calls" a tool as text anyway.

`rig/.plan-paid-five-hundred-floor.py` moves `local_floor` to `qwen3:4b`. The policy is patched as **text**,
not through `yaml.safe_dump`, because it carries comments the dumper would delete - the same choice
`rig/.a-key-nobody-has-unroute-and-mark.py` documents. Before writing it re-parses both versions and refuses
if any top-level key other than `local_floor` moved, and asks ollama whether it actually holds the new tag:
a floor that is not pulled is the same defect with a different message.

## Proof

`model-daily-cap`, the same command that said `Nobody exhausted a daily allowance` on every run for four
days, run `--dry-run` immediately after the patch:

```
restored gemini-3.8-flash (blocked since 2026-09-11)
restored gemini-3.6-flash (blocked since 2026-09-10)
restored gemini-3.5-flash (blocked since 2026-09-10)
restored gemini-3.5-flash-lite (blocked since 2026-09-09)
restored moonshotai/kimi-k3 (blocked since 2026-09-08)
restored reasoning-fb1 (blocked since 2026-09-08)
restored google/gemma-4-26b-a4b-it:free (blocked since 2026-09-08)
restored gemini-3.7-flash (blocked since 2026-09-08)
(--dry-run: the policy was not changed)
```

then for real, which lifts them and calls `rebuild()` - `model-plan --apply --write`, with live verification
of every candidate, through the one door. Measured against the backup taken before the lift:

```
lines:            before=778  after=404
auto-deny marks:  before=63   after=0
deny blocks:      before=93   after=30      no name carries more than one block any more
deny keys:        before=34   after=28
```

Every duplicate went with the rule it duplicated, and the hand-written denies
(`poolside/laguna-xs-2.1`, `nvidia_nim/moonshotai/kimi-k3`, `codestral-2508`, `minimaxai/minimax-m3` …) were
left alone, because they carry no `# auto: daily limit` mark. Two of the eight restored names keep a key in
the file for exactly that reason - `moonshotai/kimi-k3` and `google/gemma-4-26b-a4b-it:free` each had a
hand-written block beside the auto ones, which is why 34 keys became 28 rather than 26.

`plan-paid` got a lane back. One deployment and no fallbacks row became a head and five:

```
plan-paid      openai/kimi-k3                   (opencode-go subscription)
plan-paid-fb1  nvidia_nim/moonshotai/kimi-k3
plan-paid-fb2  nvidia_nim/z-ai/glm-5.3-flash
plan-paid-fb3  openai/qwen3.8-max
plan-paid-fb4  ollama/qwen3:4b                  (the floor - now a model that loads)
plan-paid-fb5  openai/deepseek-v4.1-flash

fallbacks: {'plan-paid': ['plan-paid-fb1','plan-paid-fb2','plan-paid-fb3','plan-paid-fb4','plan-paid-fb5']}
           + the four inner rungs
```

`llm-verify`, the rig's own verifier, all 13 lanes, **no FAIL row**:

```
plan           plan                              3.1s
plan-paid      plan-paid                         2.6s
reasoning      reasoning                         1.0s
review         review                            1.1s
bulk           bulk                              2.5s
mistral        nvidia_nim/z-ai/glm-5.3-flash    10.9s
devstral       nvidia_nim/z-ai/glm-5.3-flash    13.0s
agent          nvidia_nim/z-ai/glm-5.3-flash     3.7s
fast           fast                              0.3s
code           code                              0.6s
gemini         nvidia_nim/z-ai/glm-5.3-flash    13.3s
vision         vision                            1.0s
smart-reserve  smart-reserve                    37.7s
```

against the baseline taken an hour earlier, which is the same run with one row different:

```
plan-paid      FAIL                              5.2s  HTTP Error 500: Internal Server Error
```

Three more calls at the lane, and the journal on both sides of the change:

```
  1  HTTP 200    3.8s  served=plan-paid  'ok'
  2  HTTP 200    2.6s  served=plan-paid  'ok'
  3  HTTP 200    2.5s  served=plan-paid  'ok'

  plan-paid 500s relayed to a caller, today 00:00-13:00, before any of this  2  ['10:29:35', '10:29:41']
  plan-paid 500s relayed to a caller, since the fix was applied              0  []
```

And the fact worth more than the status code - the lane's **head** is answering, not its tail:

```
x-litellm-model-group: plan-paid
x-litellm-attempted-retries: 0
x-litellm-attempted-fallbacks: 0
x-litellm-response-duration-ms: 1391.645
```

Zero retries and zero fallbacks means the first deployment in the chain served the request in 1.4 s. Before
this, the only deployment in the chain could not be loaded at all.

Both patch scripts were run twice. The second run of each:

```
already applied: current_blocks() already reads the quoted form - nothing to do
already applied: local_floor is qwen3:4b - nothing to do
```

## What was changed

| file | change | backup |
|---|---|---|
| `/usr/local/bin/model-daily-cap` | `current_blocks()` reads the quoted form `add_block()` writes; newest date wins | `.bak-plan-paid-five-hundred` (30646 b) |
| `/etc/litellm/providers.yaml` | `local_floor: qwen3:8b` -> `qwen3:4b`, with the measurement in a comment | `.bak-plan-paid-five-hundred` (31557 b) |
| `/etc/litellm/providers.yaml` | 8 stale dated denies, 63 blocks in all, lifted - **by `model-daily-cap` itself**, not by hand | (as above) |
| `/etc/litellm/config.yaml` | re-planned by `model-plan --apply --write` via `model-daily-cap`'s own `rebuild()` | `.bak-plan` (by `model-plan`) |

Patch scripts, each idempotent, each refusing to install what it did not expect:
`rig/.plan-paid-five-hundred-dailycap.py`, `rig/.plan-paid-five-hundred-floor.py`.

## Not this, and deliberately not touched

* **No credential decision was involved.** `plan-paid` runs on the `opencode-go` subscription and
  `OPENCODE_API_KEY` has been in `/etc/litellm/.env` throughout; the lane's head is serving on it right now.
  Nothing here belongs to `rig-model-04` (new provider accounts), and no key material was read, printed or
  written.
* **`litellm.service` was restarted once at 22:35:11 by something outside this work** - no reload unit fired,
  no timer was due - which killed six rows of the first baseline sweep mid-run. The sweep was simply re-run.
  Worth a line only so the next reader does not attribute those `Connection refused` rows to the gateway.

## What is still owed

* The other consumers of `current_blocks()` were fixed by the same change, but nothing **tests** that
  `add_block()` and `current_blocks()` agree. They disagreed silently for days and the tool reported success
  the whole time. A round-trip assertion - write a block, read it back, lift it - belongs in whatever passes
  for this rig's test surface, so the next format change cannot part them again.
* `model-plan` uses `local_floor` without ever asking whether the local model can be loaded. The floor is
  correct today because it was measured by hand today; a future `ollama pull` of something larger, or less
  RAM in the container, puts it straight back. The planner should probe the floor the way it probes
  everything else, and refuse to write a deployment it could not load.
* Seven other tiers (`code`, `review`, `reasoning`, `plan`, `fast`, `bulk`) were carrying the same stale
  denies. They never went red because their chains are long enough to hide a missing rung - which is the same
  quiet failure `rig-model-14` described. They are all planning against the full pool again as of tonight,
  but nobody measured what they were losing to it in latency while they were not.
