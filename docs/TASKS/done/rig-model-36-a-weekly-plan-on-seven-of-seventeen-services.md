---
id: rig-model-36-a-weekly-plan-on-seven-of-seventeen-services
project: free-llm
source: measurement
severity: critical
evidence:
  - "`/etc/litellm` git history, the file the whole catalogue depends on: `providers-registry.json` is 53679 bytes at `d4a0587` (2026-09-13 00:36:13), **0 bytes** at `fbca34f` (02:26:56), and 53679 bytes again at `cbf2516` (07:20:52) - the hypervisor's hard reboot truncated it and it stayed empty for five hours"
  - "`journalctl --list-boots`: boot 0 begins 2026-09-13 02:13:15 EEST; boot -1 ends 01:23:16. `the provider registry could not be read: Expecting value: line 1 column 1 (char 0)` appears **31** times on boot 0, first at 02:19:15 and last at 07:11:56, and **0** times on boot -1"
  - "`model-catalog.json` per snapshot commit, services/models: `22a4512` (09-09) 16/1133, `ac35d31` (09-10) 16/1126, `13accf1` (09-11) 16/1137, `22ffca4` (09-12) **17/1134**, `7700618` and `ce40c9d` (09-13) **7/245** - ten services gone: cerebras, cline_pass, deepinfra, huggingface, kilo, llm7, novita, ollama_cloud, vercel, zenmux"
  - "reproduced on the live host, 2026-09-13: `PROVIDER_REGISTRY=/tmp/.empty-registry.json provider-discover --all --merge` prints `the registry could not be read: Expecting value: line 1 column 1 (char 0)` and exits **1**"
  - "`model-refresh` ran it as `provider-discover --all --merge 2>&1 | grep -E \"models,|merged into|need paid|--\" | tail -20`: that message matches none of the four patterns and the pipe returns the exit status of `tail`, so the merge step failed **silently, printing nothing at all**"
  - "`model-autoroute-apply.service` started 05:18:42, `model-plan` printed its own `[!] the provider registry could not be read` at 05:19:25, `Wrote /etc/litellm/config.yaml` at 05:21:37, `Finished` at 05:22:07 - it ranked every lane on the 7-service catalogue and installed the result. Next scheduled run: **Sun 2026-09-20 05:19:56**"
  - "lane heads before the run (`config.yaml.autoroute-prev`, the copy it took at 05:21) vs after: `review` moved from `openrouter/inclusionai/ling-3.0-flash-sante:free` to **`openai/deepseek-v4.1-flash`** - the paid opencode-go subscription - and `reasoning` from `openai/deepseek-v4.1-flash` to `openai/glm-5.3`, paid before and after"
  - "`guard.json` written 07:46 still listed `usable_lanes: [code, review, reasoning]`, all three `verdict: ok` - nothing in the health surface said a lane had moved onto the paid plan"
  - "`/etc/model-autoroute.conf` **does not exist** on this host, so `model-autoroute.notify()` returns at `if not url: return` - every alarm this script has ever raised, including `Autoroute: gathering the data failed`, went to the journal and nowhere else"
  - "cost accounting cannot see it: `journalctl -b 0 | grep -c 'not in.*cost map'` = **849** `register_model: … not in built-in cost map … cache cost fields will default to 0` warnings this boot, so LiteLLM's own `$` figures are zero for every opencode-served deployment"
  - "the only real meter, `opencode-usage.json` weekly window: 36.0% (09-10 00:01Z), 37.0% (09-12 21:32Z), **38.0%** (09-13 04:00:43Z, ~1h40m after the bad plan went live), 39.0% after this repair's own verification calls"
acceptance: "`model-catalog.json` holds ~17 services / ~1130+ models again; `model-plan --check` no longer reports missing enabled services; the lane heads are the ones the *complete* catalogue supports and `review` is off the paid subscription; `llm-verify` shows no FAIL row; and `model-autoroute` refuses to propose or install anything when `providers-registry.json` cannot be read, alerting through `rig-notify` instead - demonstrated against a zero-byte and a provider-less registry"
generated_by: measurement
---

# A weekly plan ranked on seven of seventeen services

This is an incident, not a finding. It was live for three hours when it was caught and it was scheduled to
stay live for a week.

The hypervisor's hard reboot brought LXC 104 back at 02:13:15 and left one file behind at zero bytes:

```
/etc/litellm git:  d4a0587  2026-09-13 00:36:13   providers-registry.json  53679 bytes
                   fbca34f  2026-09-13 02:26:56   providers-registry.json       0 bytes
                   cbf2516  2026-09-13 07:20:52   providers-registry.json  53679 bytes
```

That is the crash-truncation shape this rig has seen before on an unclean stop. What makes it an incident
rather than a nuisance is the chain it sits at the head of.

## The chain

`model-catalog` asks the seven services it describes by hand. The other ten come from
`provider-discover --all --merge`, which reads `providers-registry.json` to know what to ask. With the file
empty, that step dies:

```
$ PROVIDER_REGISTRY=/tmp/.empty-registry.json provider-discover --all --merge
the registry could not be read: Expecting value: line 1 column 1 (char 0)
exit=1
```

One line, and a correct non-zero exit. `model-refresh` then threw both away:

```bash
provider-discover --all --merge 2>&1 | grep -E "models,|merged into|need paid|--" | tail -20
```

The message matches none of the four patterns, so nothing was printed; the pipe returns `tail`'s status, so
`model-refresh` returned 0. The merge did not happen and **no output anywhere said so**. The catalogue was
left at exactly the half `model-catalog` can produce alone:

| snapshot | date | services | models |
|---|---|---:|---:|
| `22a4512` | 2026-09-09 | 16 | 1133 |
| `ac35d31` | 2026-09-10 | 16 | 1126 |
| `13accf1` | 2026-09-11 | 16 | 1137 |
| `22ffca4` | 2026-09-12 | **17** | **1134** |
| `7700618` / `ce40c9d` | 2026-09-13 | **7** | **245** |

Missing: cerebras, cline_pass, deepinfra, huggingface, kilo, llm7, novita, ollama_cloud, vercel, zenmux.

Then the weekly planner ran on it. It even said the words:

```
05:18:42  Starting model-autoroute-apply.service …
05:19:25  [!] the provider registry could not be read: Expecting value: line 1 column 1 (char 0)
05:21:37  Wrote /etc/litellm/config.yaml in one step
05:22:07  Finished model-autoroute-apply.service
```

It flagged the data as unreadable and planned on it anyway.

## What it cost, exactly

The honest accounting matters here, because two of the three paid lanes were **not** caused by the
corruption:

| lane | before the 05:18 run | after it | on the restored catalogue |
|---|---|---|---|
| `plan` | `openai/deepseek-v4.1-flash` (paid) | `nvidia_nim/z-ai/glm-5.3-flash` | `openai/minimax-m3` (paid) |
| `code` | `nvidia_nim/z-ai/glm-5.3-flash` | `openrouter/…/ling-3.0-flash-fin:free` | unchanged |
| `review` | `openrouter/…/ling-3.0-flash-sante:free` | **`openai/deepseek-v4.1-flash` (paid)** | **`nvidia_nim/z-ai/glm-5.3-flash` (free)** |
| `reasoning` | `openai/deepseek-v4.1-flash` (paid) | `openai/glm-5.3` (paid) | `openai/glm-5.3` (paid) |
| `fast` | `nvidia_nim/z-ai/glm-5.3-flash` | `mistral/codestral-2508` | unchanged |
| `bulk` | `nvidia_nim/z-ai/glm-5.3-flash` | `nvidia_nim/meta/muse-glimmer-30b` | unchanged |

`reasoning` sits on the paid subscription on the complete catalogue too, so it is a decision, not a pin, and
it was left alone. `plan` was paid before the bad run and is paid again after the repair - and its free head
in between was measurably `dead` in `guard.json` (75 s timeout). **The one lane the corruption actually
moved onto the paid plan is `review`**, and it is back on a free head.

Nothing in the rig would have shown this. `guard.json`, written at 07:46, still read:

```json
"usable_lanes": ["code", "review", "reasoning"]
```

with all three at `verdict: ok`. And LiteLLM's own spend figures are structurally blind to opencode: this
boot alone it logged **849** `register_model: … not in built-in cost map … will default to 0` warnings, so
the `$` column for those deployments is zero by construction. The only real meter is `opencode-usage.json`:
weekly 36.0% on 09-10, 37.0% on 09-12, **38.0%** at 04:00:43Z - about an hour and forty minutes after the
bad plan went live - and 39.0% now, after this repair's own verification calls. A single point of weekly
budget is inside the normal daily drift; the exposure that mattered was the six remaining days.

## Why nobody was told

`model-autoroute` has one alarm, and it has never worked:

```python
def notify(title, body):
    url = settings().get("ntfy")
    if not url:
        return                      # /etc/model-autoroute.conf does not exist on this host
```

So even the paths that *do* fail loudly - `Autoroute: gathering the data failed` - reached the journal only.

## The repair

Three parts, in order.

**1. The registry.** Restored (byte-identical, 53679 bytes) from the repository mirror, and confirmed:
`providers-registry.json` parses and names 49 providers.

**2. The catalogue, for real.** `model-catalog --top 3` gives 7 services / 245 models - that is its normal
output alone. `provider-discover --all --merge`, the step that had been skipped, then completed with
`15 of 35 answered` and brought it to **17 services / 1139 models**, against the known-good 17/1134 of
2026-09-12. All ten missing services are back, cerebras and llm7 among them, and `model-plan` no longer
prints `[!!] not in the catalogue: cerebras, llm7`.

**3. The plan, re-run on the restored data.** `model-plan --apply` first (proposal only, nothing installed),
then `model-plan --apply --write`. Its own live-call verification did its job on the way in - it rejected
`poolside/laguna-s-2.1:free` on `HTTP 429` and kept `code` where it was. `model-autoroute --apply` was
deliberately **not** used: it would have re-run `model-context-bench`, which another agent was actively
working on the same night.

## Making it loud next time

Two changes, `rig/autoroute-refuses-an-unreadable-registry.py` (idempotent; `ast.parse` for the Python file
and `bash -n` for the shell one before install; `.bak-a-weekly-plan-on-seven-of-seventeen` beside each;
`os.replace` after `fsync`):

| file | change |
|---|---|
| `/usr/local/bin/model-autoroute` | `registry_is_readable()`, retried 3× 10 s apart, called before any evidence is gathered. On failure: say so, alert, `return 1` - no proposal, no install, previous plan stands. `notify()` now goes through `rig-notify` unconditionally, so a missing `.conf` cannot silence it. |
| `/usr/local/bin/model-refresh` | captures `provider-discover`'s exit status **before** the pipe and exits with it. `model-autoroute` already treats a non-zero `model-refresh` as fatal, so this closes the general case, not just this one. |

The retry is there on purpose: a read that lands mid-write is not an outage, and refusing the weekly plan
over one unlucky microsecond would be its own bug.

## Proof

Refusal, against a zero-byte registry:

```
   the provider registry did not read (Expecting value: line 1 column 1 (char 0)) - again in 1 s
   the provider registry did not read (Expecting value: line 1 column 1 (char 0)) - again in 1 s
=== refusing to plan: …/.broken-registry.json cannot be read (Expecting value: line 1 column 1 (char 0))
    the live config is untouched and no proposal was built - the previous plan stands.
Autoroute refused to plan: the provider registry is unreadable
exit=1
```

and against one that parses but names nobody - the shape a half-written file takes:

```
=== refusing to plan: … cannot be read (it parses, but it describes no providers)
exit=1
```

Both were run against a scratch copy pointed at a throwaway file with `rig-notify` stubbed to `echo`, so no
false alarm was sent and the live registry was never touched. Against the real file the same function
answers `(True, '49 providers')`.

`model-refresh`, with a broken registry and the slow steps stubbed:

```
  [!!] provider-discover --all --merge failed (exit 1): the catalogue now holds only the
       services model-catalog asks directly, and a plan ranked on it would see a fraction of the
       models. Stopping here rather than proposing one.
the registry could not be read: Expecting value: line 1 column 1 (char 0)
exit=1
```

and with the registry intact it reaches `=== 5/5 the plan: verified by a real call`.

The patched `model-autoroute --check` then ran end to end on the live host, passed the gate without a word,
and produced a proposal - the daily timer is not broken. Both halves of the patch script were run twice:

```
/usr/local/bin/model-autoroute: already carries the registry gate - nothing to do.
/usr/local/bin/model-refresh: already catches provider-discover's exit status - nothing to do.
```

Live state after the repair:

```
plan       openai/minimax-m3
code       openrouter/inclusionai/ling-3.0-flash-fin:free
review     nvidia_nim/z-ai/glm-5.3-flash          <- off the paid subscription
reasoning  openai/glm-5.3
fast       mistral/codestral-2508
bulk       nvidia_nim/meta/muse-glimmer-30b
plan-paid  openai/qwen3.8-max
catalogue: services=17 models=1139
```

`llm-verify`, all 13 lanes, no FAIL row:

```
plan           plan                                  1.2s
plan-paid      plan-paid                             2.4s
reasoning      reasoning                             0.6s
review         review                                7.1s
bulk           bulk                                  2.4s
mistral        ollama_chat/qwen3:8b                  6.6s
devstral       ollama_chat/qwen3:8b                 10.9s
agent          agent                                 1.5s
fast           fast                                  0.5s
code           code                                  1.0s
gemini         nvidia_nim/meta/muse-glimmer-30b      3.4s
vision         nvidia_nim/meta/muse-glimmer-30b      5.5s
smart-reserve  smart-reserve                        15.7s
```

## Is this `rig-host-32`?

No. `rig-host-32` is about nothing reboot**ing** the hypervisor; this is about what one reboot **left
behind** inside a container. They share an ancestor - the same unclean stop - but not a cause and not a fix.
The family resemblance that does hold is the other one named tonight: a guard that logs a warning about its
own inputs and then proceeds on them anyway, the same shape as `rig-host-29`'s stack ordering and
`oh-context-patch.py`.

## What is still owed

* **Nothing checks that the catalogue is whole.** The gate added here catches the registry, which is the
  cause seen today. It would not catch a catalogue that collapsed for a different reason - a provider API
  down at exactly the wrong minute, say. `model-catalog.json` carries its own `counts`; comparing a fresh
  one against the last known-good shape, and refusing a replan on a large unexplained shrink, is the
  general form of this fix and is not done.
* **`providers-registry.json` has no integrity check and no atomic writer.** It is read by eight tools and
  written by none of them; it survived as a zero-byte file for five hours with every reader complaining and
  none refusing. A validity check at boot - or simply restoring it from the `/etc/litellm` git snapshot
  when it does not parse - would have closed this before the 05:18 timer.
* **`model-reliability` is broken and has been all along.** Every `model-refresh` run, including the daily
  and weekly planners, prints `model-reliability: command substitution: line 20: syntax error near
  unexpected token 'at'` followed by `ERROR: syntax error at or near "#"` from Postgres - a comment inside
  a heredoc that is being word-split. Step 2 of 5 of the evidence gathering has been returning nothing.
  Untouched here: it is a separate defect with a separate blast radius.
* **`guard.json` has no notion of a lane's cost.** `usable_lanes` answered `ok` throughout, because a paid
  head answers just as well as a free one. A lane that moves onto the paid subscription is a fact worth
  surfacing next to its verdict.
