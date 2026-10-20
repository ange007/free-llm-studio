---
id: rig-model-15-three-small-gateway-findings
project: free-llm
source: measurement
severity: minor
evidence:
  - "`SESSION-2026-09-10-rig.md` §1.5 noted three findings in passing and gave none of them a task file: four orphaned deployments answering `410 Gone`, `rig-carry-tools` not carrying `model-catalog.json`, and `llm-verify` not covering `plan` / `plan-paid`"
  - "2026-09-10 12:31, one request per name on LXC 104: `plan-fb-nim`, `reasoning-fb-nim`, `review-fb-nim`, `code-fb-nim` each `HTTP 410 ... Nvidia_nimException - 410 Gone - The model 'minimaxai/minimax-m3'`, all four carrying `nvidia_nim/minimaxai/minimax-m3`, which `providers.yaml` denies for the `nim` provider"
  - "2026-09-10 13:00: the gateway's `/etc/litellm/model-catalog.json` is `bytes 304977 mtime 2026-09-10 04:49:45 \"keyless\" 910 baskets 16 rows 1126`; the mirror's copy is `bytes 125818 mtime 2026-09-07 16:41:20 \"keyless\" 0 baskets 7 rows 241`"
  - "2026-09-10 12:58, a clean `llm-verify` run: eleven rows - `reasoning review bulk mistral devstral agent fast code gemini vision smart-reserve` - and no `plan` row at all, `EXIT:0`"
acceptance: "the four dead deployments are gone from the live config with no chain link left resolving to nothing; the mirror's `model-catalog.json` matches the gateway's by sha256; `llm-verify` names `plan` and `plan-paid` and both answer; and `llm-verify` passes with every lane after all three"
generated_by: measurement
---

# Three small findings on the gateway, and one of them is bigger than it looked

None of the three was worth its own document on the night it was measured. Two were as contained as they
looked. The first was not: investigating *why* the four dead deployments survived found a name-resolution
mismatch that also blinds `policy-drift`, and the correct fix reaches a **live** deployment - so the fix
itself is left as the owner's decision and only the four orphans were removed.

## Closed 2026-09-10

---

## 1. Four orphaned deployments answer `410 Gone`

### Before

One request per name, `rig/.four-orphans-answer-410-probe.py`, 2026-09-10 12:31:

```
group sizes in the live config:
   plan-fb-nim        1 deployment(s): nvidia_nim/minimaxai/minimax-m3
   reasoning-fb-nim   1 deployment(s): nvidia_nim/minimaxai/minimax-m3
   review-fb-nim      1 deployment(s): nvidia_nim/minimaxai/minimax-m3
   code-fb-nim        1 deployment(s): nvidia_nim/minimaxai/minimax-m3
   minimax            1 deployment(s): nvidia_nim/minimaxai/minimax-m3
   critic             1 deployment(s): gemini/gemini-3.5-flash-lite

chain rows naming any of them:
   fallbacks                  minimax -> ['smart-reserve', 'mistral', 'agent']
   fallbacks                  critic -> ['fast', 'gemma26', 'minimax', 'agent']
model_group_alias rows naming any of them: none

   plan-fb-nim        HTTP 410    1.2s  Nvidia_nimException - Error code: 410 - 'Gone', "The model 'minimaxai/mi
   reasoning-fb-nim   HTTP 410    0.1s  Nvidia_nimException - Error code: 410 - 'Gone', "The model 'minimaxai/mi
   review-fb-nim      HTTP 410    0.1s  Nvidia_nimException - Error code: 410 - 'Gone', "The model 'minimaxai/mi
   code-fb-nim        HTTP 410    0.1s  Nvidia_nimException - Error code: 410 - 'Gone', "The model 'minimaxai/mi
   minimax            ANSWERS    68.8s  served=nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b
   critic             ANSWERS     0.4s  served=critic
```

Two things in that block that the original note did not have. There is a **fifth** deployment of the same
denied model, `minimax`, and it is not an orphan: `fallbacks` names it from `critic`. And it is the only
deployment its group has - so `minimax` answers **68.8 s** (122.2 s on a later probe) by 410-ing on its own
head and walking `smart-reserve`. That is a live cost, not a lie about capacity.

### It is the write-path gate, and it is not only `model-plan`

The question was: does `model-plan` fail to check a deployment's model against the deny list at write
time, or were these written before the deny and nothing prunes them? **The former, structurally** - and
three independent mechanisms had to all miss them:

* **`model-plan`'s planning filter is correct.** `denied()` resolves a pattern through `deny_names()` -
  *"The three names a deny pattern could have been written with"* - so no planning pass would choose this
  model on NIM.
* **`model-plan`'s write-path prune is not.** The `denies` block before the write (near :2582), the gate
  whose comment says a denied model *"keeps no deployment either ... a standalone entry is reachable by
  name even when no chain mentions it"*, compares against the bare name only:

  ```python
  bare = str(params.get("model") or "").split("/")[-1]
  ...
      if str(pattern) not in bare:
          continue
  ```

  The pattern is `minimaxai/minimax-m3`; `bare` is `minimax-m3`. `"minimaxai/minimax-m3" in "minimax-m3"`
  is false, so the gate skips it forever. **7 of the policy's deny patterns carry a `/`** - the count was
  30 patterns at 12:31 and 31 at 13:06, because a repair pass rewrote `providers.yaml` at 12:52 - and every
  one of the seven is invisible to this gate in exactly the same way.
* **`model-prune`, the tool whose job it is, cannot see them either.** It probes all four every day and
  the failure never arrives as the "gone" it needs on three separate days, because `rpm: 1` plus
  `enable_pre_call_checks` refuses the request before the provider is asked:

  ```
  2026-09-10T10:24:56 plan-fb-nim did not answer, but this is not "gone" (HTTP 429 {"error":{"message":"No deployments available for selected mo) — not counted
  2026-09-10T10:26:59 reasoning-fb-nim did not answer, but this is not "gone" (HTTP 429 ...) — not counted
  2026-09-10T10:27:18 review-fb-nim did not answer, but this is not "gone" (HTTP 429 ...) — not counted
  ```

  And its own rule *"the last remaining deployment of an alias, which would turn «slow» into «no such
  model»"* would refuse anyway: each of the four **is** the last deployment of its alias.

Not a stale-file story either: the whole write path ran four times today - `model-repair` at 10:44,
12:45, 12:46 and 12:48, each time *"Wrote /etc/litellm/config.yaml in one step"* - and left all five in
place every time.

`policy-drift` has the **same** blind spot, and it is the drift check `litellm-reload` runs on every
restart. Its per-deployment loop is `bare = model.split("/")[-1]` followed by `if str(pattern) not in
bare: continue`, which is why, with a denied model live on the `minimax` group, it still says:

```
  the applied config obeys the policy: 78 deployments, 1 paused basket(s), 3 unfit pattern(s), 31 deny rule(s)
```

### What was changed: the four orphans, and nothing else

`rig/.four-orphans-answer-410.py` - dry against a copy with the reload stubbed first, then for real. Text
edits by line index with an assertion on every block, `yaml.safe_load` before installing, `os.replace`
after `fsync`, and the same alias-aware care `rig-model-14` needed: the script refuses to run if any of the
three chain kinds or `model_group_alias` names one of the four, and asserts afterwards that
`router_settings` is byte-identical and that no link resolves to nothing.

```
removing 4 block(s) from /etc/litellm/config.yaml:
   lines 381-390 (10)  reasoning-fb-nim
   lines 391-400 (10)  review-fb-nim
   lines 401-410 (10)  code-fb-nim
   lines 411-420 (10)  plan-fb-nim
chain links resolving to nothing after removal: 0
backup: /etc/litellm/config.yaml.bak-four-orphans-answer-410
deployments 82 -> 78 | fallbacks 122 | content_policy 4 | context_window 7 | aliases 42
litellm-reload exit 0
   restarted and ready - four orphaned deployments of a denied model removed (410 Gone)
```

The dry run's `diff` was exactly those 40 lines and nothing else.

### After

```
   plan-fb-nim        0 deployment(s): -        HTTP 400  Invalid model name passed in model=plan-fb-nim
   reasoning-fb-nim   0 deployment(s): -        HTTP 400  Invalid model name passed in model=reasoning-fb-nim
   review-fb-nim      0 deployment(s): -        HTTP 400  Invalid model name passed in model=review-fb-nim
   code-fb-nim        0 deployment(s): -        HTTP 400  Invalid model name passed in model=code-fb-nim
   minimax            1 deployment(s): nvidia_nim/minimaxai/minimax-m3   ANSWERS 122.2s
   critic             1 deployment(s): gemini/gemini-3.5-flash-lite      ANSWERS   0.6s
```

`chain-audit` exit 0; `model-plan --check` exit 0 (*"every tier has a head, and every deployment reads a
key that exists; nothing was written"*); re-running the removal prints `already removed ... nothing to do`.
Nothing regenerates the names: `grep -rn -- "-fb-" /usr/local/bin/` (backups excluded) returns **0** lines,
so no tool constructs a `<lane>-fb-nim`, and `model-plan` only ever *keeps* such an entry from the live
file. The one way they return is a restore from a backup older than today.

### Left for the owner, deliberately

Fixing the compare is a four-line change in `model-plan` (and the same again in `policy-drift`), and it is
the right fix. It is not being made here because it does not stop at dead deployments. Measured before and
after the removal (`rig/.deny-drops-a-vendor-prefixed-name-measure.py`):

```
before:  the live write path would drop 0 deployment(s)
         a deny_names-style compare would drop 5 deployment(s)   [the four orphans + minimax]
after:   the live write path would drop 0 deployment(s)
         a deny_names-style compare would drop 1 deployment(s)
            minimax   nvidia_nim/minimaxai/minimax-m3   (minimaxai/minimax-m3)
         after removing them, chain links that resolve to nothing: 1 [('fallbacks', 'critic', 'minimax')]
```

So the corrected gate would, on the next `model-plan --apply --write` - which `model-repair` reaches by
itself, four times today - delete the **only** deployment of a routed group and leave `critic`'s chain
naming a group that no longer exists. `minimax` would stop answering in 68 s and start answering
`Invalid model`. The deny's own reason says where the answer is (*"the OpenRouter copy answers in 1-3 s"*),
which makes this a re-pointing decision about a live lane, not a pruning one. **Owner's call**, and the
three pieces of it are: correct the compare in `model-plan` and `policy-drift`; give the `minimax` group a
head that is not denied; and decide whether that gate may ever empty a group a chain names, or must refuse
loudly instead.

---

## 2. `rig-carry-tools` did not carry `model-catalog.json`

### Before

`rig-carry-tools` (hypervisor `192.168.1.152`, `rig-carry-tools.timer`, `OnUnitActiveSec=1h`) reads two
lists and nothing else. `model-catalog.json` was in neither:

```bash
FILES="config.yaml providers.yaml providers-registry.json health.json usage.json guard.json bench.json
       bench-big.json quality-index.json reliability.json"
```

```
/etc/litellm/model-catalog.json                                (LXC 104, the gateway)
  bytes 304977  mtime 2026-09-10 04:49:45  "keyless" 910  baskets 16  rows 1126
/mnt/mega/free-llm/devtools-stacks/litellm/model-catalog.json  (LXC 109, the MEGA mirror)
  bytes 125818  mtime 2026-09-07 16:41:20  "keyless"   0  baskets  7  rows  241
```

Three days old, 7 baskets against 16, and **no `keyless` field at all** - so `rig-model-14`'s 147-row
catalogue edit existed only on the gateway, and an agent reasoning about capacity from the mirror could not
see which baskets have a key. The mirror's copy dated from the manual seeding of 2026-09-07 16:41; every
file in that directory carrying that timestamp is one the two lists do not carry, and the hourly run had
never touched it.

### The change, and after

`rig/.the-mirror-carries-the-catalogue.py` - line-index edit with assertions, `bash -n` before installing,
`os.replace` after `fsync`, `.bak-the-mirror-carries-the-catalogue` beside the file, idempotent.

```
FILES now reads:
  FILES="config.yaml providers.yaml providers-registry.json health.json usage.json guard.json bench.json
         bench-big.json quality-index.json reliability.json
       model-catalog.json"
```

Then one run - `carried 36 file(s) from 104 to /mnt/mega/free-llm/devtools-stacks/litellm` - and the two
copies are the same file:

```
effb7ba2d4b3fea52e0fc322edb6d3a32a95bd7deb2ff71f7ca56ff9df3baf2f  /etc/litellm/model-catalog.json
effb7ba2d4b3fea52e0fc322edb6d3a32a95bd7deb2ff71f7ca56ff9df3baf2f  /mnt/mega/.../litellm/model-catalog.json
  bytes 304977  "keyless" 910  baskets 16  rows 1126     (both)
```

The mirror's mtime reads `2026-09-10 10:02:08` against the gateway's `04:49:45` because **LXC 109 reports
UTC** while 104 and the hypervisor are on EEST; 10:02 UTC is 13:02 EEST, the moment of the copy. The
sha256 is the proof of freshness, not the timestamp. The tool's own key-shaped-string scan ran over
everything it wrote and found nothing.

One thing found and not changed: the tool `model-catalog` itself is in neither list either, so the mirror's
copy of it is also from 2026-09-07 16:41. So are `probe.json`, `model-score`, `nim-triage`, `model-setup`
and a dozen others. Adding the catalogue closed the finding as measured; deciding what else the mirror owes
an agent is a list worth reviewing once, not guessing at here.

---

## 3. `llm-verify` did not cover `plan` / `plan-paid`

### Before

A clean run at 12:58 with the proxy ready - eleven rows, and no `plan`:

```
reasoning      reasoning                                      0.7s
review         review                                         3.2s
bulk           bulk                                           1.5s
mistral        nvidia_nim/poolside/laguna-xs-2.1              2.6s
devstral       nvidia_nim/poolside/laguna-xs-2.1             63.9s
agent          agent                                         12.2s
fast           fast                                           0.4s
code           code                                           1.1s
gemini         nvidia_nim/nvidia/nemotron-3-super-120b-a12b   9.2s
vision         nvidia_nim/nvidia/nemotron-3-super-120b-a12b   3.2s
smart-reserve  smart-reserve                                 54.1s
EXIT:0
```

This is why `rig-model-14` had to write `.plan-chain-end-to-end.py` to measure a lane the verifier never
named - the lane that then turned out to have a dead head, a dead first fallback, and 86% of that day's
refusals.

### The change, and after

`rig/.llm-verify-asks-about-the-plan-lane.py`: `ALIASES` gains the two lane heads, at the front, with the
reason in a comment. `ALIASES` is the only thing the loop reads, so nothing else changed.
`ast.parse` before installing plus an assertion on the parsed list (13 names, no duplicates, `plan` and
`plan-paid` first); `os.replace` after `fsync`; `.bak-llm-verify-asks-about-the-plan-lane`; idempotent.

```
llm-verify now asks about 13 aliases: plan, plan-paid, reasoning, review, bulk, mistral, devstral,
                                      agent, fast, code, gemini, vision, smart-reserve
```

## Acceptance, and the final run

Every lane, 2026-09-10 13:06, after all three changes:

```
plan           plan                                           1.6s
plan-paid      plan-paid                                      1.5s
reasoning      reasoning                                     26.1s
review         review                                         1.7s
bulk           bulk                                           3.2s
mistral        poolside/laguna-xs-2.1:free                   33.6s
devstral       nvidia_nim/poolside/laguna-xs-2.1             17.6s
agent          agent                                         12.0s
fast           fast                                           0.5s
code           code                                           1.0s
gemini         nvidia_nim/nvidia/nemotron-3-super-120b-a12b  14.7s
vision         nvidia_nim/nvidia/nemotron-3-super-120b-a12b   8.0s
smart-reserve  smart-reserve                                 62.1s
EXIT:0
```

Thirteen aliases, all answering, `plan` at 1.6 s and `plan-paid` at 1.5 s.

## Found on the way, not fixed here

* **`llm-verify`'s exit code is meaningless.** It prints `FAIL` and returns 0 regardless. Measured at
  12:48, during a restart it did not know about: seven lanes `FAIL`, `EXIT:0`.

  ```
  agent          FAIL                                           0.0s <urlopen error [Errno 111] Connection refused>
  fast           FAIL                                           0.0s <urlopen error [Errno 111] Connection refused>
  ...
  EXIT:0
  ```

  Every earlier record of "`llm-verify` ... EXIT 0" therefore proves only that the tool ran. Not changed
  here because something may already treat a zero exit as "the tool ran"; it is a one-line change once
  somebody has looked for callers (there are none in `/usr/local/bin` or the units today).
* **`model-repair` verifies against a proxy that its own change is about to stop.** At 12:42-12:48 it
  re-planned `code`, then `reasoning`, pinned `reasoning -> auto`, and concluded:

  ```
  === the repair broke what was working (plan, code, fast) — restoring the previous config
  model-repair.service: Main process exited, code=exited, status=1/FAILURE
  ```

  Nothing was broken. `model-plan` reported `Proxy restart: ok` at 12:46:26, but that is
  `litellm-reload-pending.timer` accepting the job - the restart itself happened at **12:48:10**, 105 s
  later and after the verify. So every tier read `Connection refused`, the repair rolled a good config
  back, and the unit failed and notified. `litellm-reload --now` (which waits for readiness) is the call
  this path wants; `model-repair` should not be reading its own success through the debounce.
* The `code` lane's chain is still `ling-3.0-flash-fin:free -> laguna-xs-2.1 -> ...` with
  `chain-audit` reporting `the primary (ling-3.0-flash-fin:free) calls tools only 0.67 times out of 3` and
  `identical routes in the config: code, plan, reasoning, review` - both pre-existing, both from today's
  repair passes, neither touched here.
