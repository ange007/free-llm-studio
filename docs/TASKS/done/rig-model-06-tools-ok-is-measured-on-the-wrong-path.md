---
id: rig-model-06-tools-ok-is-measured-on-the-wrong-path
project: free-llm
source: measurement
severity: major
evidence:
  - "2026-09-09 04:30, minutes apart, two probes of the same model disagree completely: `model-guard --dry-run` (46k prompt, tools, through the proxy on the `code` lane) printed `code ok 10.0s nvidia_nim/nvidia/nemotron-3-super-120b-a12b tool call`, while `model-context-bench --tools-only` (small prompt, tools, straight to integrate.api.nvidia.com) printed `nim:nvidia/nemotron-3-super-120b-a12b tool call: 0/3: no call, only text; no call, only text; forced: no call, only text`"
  - "the same run recorded `openrouter:inclusionai/ling-3.0-flash-sa tool call: 0/3: missing fields: old_str` - a schema complaint about the bench's own tool definition, not about the model's ability to call one; that model heads the reasoning lane today"
  - "the difference is the path: the proxy applies `strip_thinking.py` (a `max_tokens` floor, `reasoning_effort` high->low, and the removal of `</function>`/`</tool_call>` markup) and the deployment's own `litellm_params`; a direct call to the provider gets none of it"
  - "`bench-big.json` holds 179 records and the planner reads `tools_ok` from them at four call sites (`model-plan` lines 274, 398, 964, 1029, 1096, 1468); `tools_unknown` demotes a candidate out of the `fast` list, so a wrong `false` costs a model its place at the head of a lane"
  - "measured distribution 2026-09-09: tools_ok True 60, False 17, None 102 of 179 records"
acceptance: "`tools_ok` for a routed deployment is measured through the gateway on the same path the rooms use, and a disagreement between `model-guard` and `model-context-bench` about the same model is impossible by construction; the planner's own `--check` prints which path each verdict came from"
generated_by: measurement
---

# `tools_ok` is measured on a path no room ever uses

`model-context-bench` asks the provider directly. The rooms ask the proxy. Between the two sit
`strip_thinking.py` and the deployment's `litellm_params`, and they are not cosmetic: the hook puts a floor
under `max_tokens` (a model that stops mid-tool-call produces "no call, only text"), lowers
`reasoning_effort` for the models that spend their whole budget thinking, and strips the `</function>` and
`</tool_call>` markup that one model family emits instead of a real call.

So the fleet carries two contradictory measurements of the same fact, and the planner believes the wrong
one. Tonight `nemotron-3-super-120b-a12b` answered a 46,000-token question with a tool call through the
proxy and "no call, only text" three times in a row directly - and it is the record from the direct call
that decides whether it may lead a lane.

## What to do

1. Measure through the proxy. Every deployment the planner writes also exists under a by-name alias, so a
   probe can name the deployment rather than the lane and still traverse the real path. Where a by-name
   alias does not exist, say so rather than falling back to the direct call.
2. Keep the direct call as a *second* verdict under its own key (`tools_ok_direct`), because the difference
   between the two is exactly the value the hook adds - and if it ever turns negative, that is worth
   knowing.
3. Fix the bench's own tool schema first: `missing fields: old_str` is the bench asking for a tool whose
   arguments it then rejects. A model must not lose its place because our fixture is wrong.
4. Print the path in `model-plan --check`, next to the health factor, so a reader can see which evidence a
   decision rests on.

## Why it is worth doing now

The refresh timer installed on 2026-09-09 (`model-bench-refresh.timer`, twelve of the oldest records a
night) will re-measure the whole config inside a week - on the wrong path. Fixing the path first turns that
timer from a way of spreading a systematic error into the thing that finally makes `tools_ok` mean
something.

**Correction, 2026-09-13 (`rig-model-27`):** the "re-measure the whole config inside a week" part of that
sentence was never true, wrong path or not. `routes_from_config()`'s own `fb<=2` cap meant the timer could
only ever reach tier primaries and their first two fallbacks - single digits out of 188 store records, not
the whole config. `rig-model-27` widened that cap to every position in the seven recognised tiers' own
fallback chains (measured live: 10 to 15 routes reachable, 7 actually measured in one run, up from a
historical 1-2/night) and corrected the unit's own comment, which made the same false claim. Reach is still
not "the whole config" by design - standalone/reserve lanes outside the tier chains are out of scope, at
~4x the cost, for lanes that never get promoted.

## Execution log, 2026-09-09 23:30 - 2026-09-10 00:15 EEST (LXC 104)

Left open. Steps 1, 3 and 4 are done and proved; step 2 is done for every deployment in the config and
proved impossible for anything outside it. The acceptance line is **not** fully met - see "what remains".

### What was built

`/usr/local/lib/free-llm/tool_probe.py` - new. The one tool-call fixture on the fleet, the one acceptance
check, and both transports. `model-context-bench` and `model-guard` import it; neither keeps a copy.
`MIN_OUT` and `AGENT_TIERS` are parsed out of `strip_thinking.py` so the probe's output ceiling cannot
drift from the hook's.

`model-context-bench` - 559 -> 363 lines. `TOOL_ASK`, `TOOL_SCHEMA`, `SYSTEM_NUDGE`, `tool_call_ok`,
`_tool_attempt`, `_google_native_tool` and `tools_rate` deleted; `measure_tools()` added, which measures
both paths and records which each was. `merge_record` merges the two paths separately, and a `None` verdict
no longer overwrites a known one (it used to, for any non-transient note).

`model-guard` - 772 -> 752 lines. Its own `record_finding` fixture deleted; it now sends
`tool_probe.TOOL_SCHEMA` with `tool_probe.TOOL_ASK` and judges with `tool_probe.judge`. It also sends
`max_tokens = 16384` rather than relying on the hook to raise 200, so its request matches the bench's.

`model-plan` - 2525 -> 2527 lines. `tools_evidence()` added next to `big_for`; `--check` prints it.

Patch scripts, with the measurement that forced each in their docstrings:
`rig/.tools-ok-through-the-proxy-{module,bench,guard,plan,migrate,stamp,legacy-stamp,shortlabel}.py`,
evidence scripts `rig/.tools-ok-through-the-proxy-{diag,proof,lanecheck,fixture-ab,timercheck}.py`.
Backups on the box: `<tool>.bak-tools-ok-through-the-proxy`, `bench-big.json.bak-tools-ok-through-the-proxy`.

### Step 1 - the fixture was wrong twice over

The model in the evidence is `inclusionai/ling-3.0-flash-sante:free` (the task file shortened the name).
Raw arguments, `openrouter.ai/api/v1`, minutes apart:

    fixture as it was (command, path, old_str; no new_str)
      unprompted   {"command": "view", "path": "/workspace/app/Sample.php", "old_str": ""}
      forced       {"command": "str_replace", "old_str": "old value", "path": "/workspace/app/Sample.php"}
    with new_str declared
      unprompted   {"command": "str_replace", "path": "/workspace/app/Sample.php",
                    "old_str": "old value", "new_str": "new value"}

So the first fault: the prompt asks for a replacement, a replacement has two sides, and the schema had one.
Verdicts on the same endpoint in the same run - the old fixture reproduced the stored note exactly:

    fixture as it was     false  0/3: missing fields: old_str; missing fields: old_str; forced: missing fields: old_str
    fixture corrected     true   2/3 - unstable (missing fields: old_str, new_str)

Declaring `new_str` then exposed the bigger fault: the `command` enum offers `view`, and looking before
editing is what a competent agent does, so the live lanes started answering `{"command": "view", ...}`.
Three fixtures, four lanes, twice each, 4k of context, through the proxy:

    lane        A command+path+old_str+new_str   B path+old_str+new_str   C guard's file+line+note
    code        0/2 missing: old_str             2/2                      2/2
    review      1/2 missing: old_str             1/2 a different name     2/2
    reasoning   0/2 missing: old_str             2/2                      1/2 HTTP 503
    plan        2/2                              2/2                      2/2

B is the fixture now installed: `edit_file(path, old_str, new_str)`, one action, no mode switch, and the
acceptance check reads the required fields out of the schema instead of keeping its own list. A fixture that
offers a defensible alternative measures which alternative the model prefers, not whether it can call a tool.

### Step 2 - measuring through the proxy, and where that is not possible

There is no by-name alias per deployment in `config.yaml`, and `model-plan` writes none - it rewrites only
the tier aliases. What does exist, measured rather than assumed:

    model = ollama_chat/qwen2.5-coder:7b                  -> 200, served the deployment
    model = <model_info.id>                               -> 200, served the deployment
    model = nvidia_nim/nvidia/nemotron-3-super-120b-a12b  -> 400 /chat/completions: Invalid model name

LiteLLM resolves a name that is not a group against `litellm_params.model`
(`router.py` `_get_deployment_by_litellm_model`, reached from `_common_checks_available_deployment`), and
that is a real deployment address carrying that deployment's `litellm_params`. For a string in **no**
deployment there is no passthrough at all - hence `unrouted` is a fact, and the direct call is never filed
in its place. The ladder, best first: a single-member group whose name the hook recognises as an agent lane
(`proxy:code-fb1`, hook raises the ceiling); any single-member group (`proxy:codestral`); the deployment's
own litellm model string (`proxy:byname`); `unrouted`.

The disagreement re-run both ways on `nvidia/nemotron-3-super-120b-a12b`:

    proxy   tools_ok        = None   unrouted: nvidia_nim/nvidia/nemotron-3-super-120b-a12b is in no deployment
    direct  tools_ok_direct = True   3/3

It led `code` at 04:30 and by 00:00 the planner had replaced it with `poolside/laguna-xs-2.1`, so the
gateway has nothing to say about it - and the stored `false 0/3: no call, only text` turns out to be `3/3`
once the fixture can express the task. Both halves of the original disagreement were real: the path *and*
the fixture.

Where a deployment exists, both verdicts land:

    openrouter:poolside/laguna-xs-2.1:free   proxy true 3/3 via proxy:code-fb1     direct true 1/1
    nim:poolside/laguna-xs-2.1               proxy true 2/3 via proxy:byname       direct None HTTP 503

### Step 3 - the second verdict, and what happened to the 180 records

`tools_ok_direct`, `tools_direct_note`, `tools_direct_rate`, `tools_direct_path`, `tools_direct_fixture`,
`tools_direct_when` for the provider's endpoint; `tools_ok`, `tools_note`, `tools_rate`, `tools_path`,
`tools_served`, `tools_floor`, `tools_fixture`, `tools_when` for the gateway.

The store held 180 records when this started, not the 179 in the evidence above, and 59/19/102 rather than
60/17/102 - the refresh had moved two overnight.

**The migration, chosen explicitly:** no `tools_ok: true` changed value, so no lane moved because of this
file. Every verdict was copied to `tools_ok_direct` - which is exactly what it measured - and stamped
`tools_direct_fixture: edit_file(command,path,old_str)`, `tools_direct_path: direct (legacy, pre-2026-09-09)`.
The 19 `false` verdicts were **voided to `null`** with the reason written into `tools_note`, because `false`
is not evidence about any model in this store: both of the two re-measured came out `true` under a fixture
that could express the task. `null` is unknown, not capable: `model-plan` still refuses to put such a model
at the head of a tool-requiring lane (lines 1029, 1096 need `is True`) and stops treating it as proven
incapable (lines 398, 964). The veto was ours.

    before   180 records   tools_ok true 59  false 19  None 102   |  no tools_ok_direct, no tools_path anywhere
    migrated 180 records   tools_ok true 59  false  0  None 121   |  tools_ok_direct true 59  false 19  None 102
    after    180 records   tools_ok true 60  false  0  None 120   |  tools_ok_direct true 61  false 18  None 101
             paths: proxy 1, direct (legacy, pre-2026-09-09) 102, not asked yet (legacy voided) 19, absent 58

The 58 with no path are records that never carried a tool measurement at all.

### Step 4 - `--check` prints the path

    bulk       nim              nvidia/nemotron-3-super-120b-a12b  health x0.98  tools ?        (direct: no) via not asked yet (legacy voided)
    code       openrouter-free  inclusionai/ling-3.0-flash-fin:free health x0.98 tools yes  33% via direct (legacy, pre-2026-09-09)
    fast       mistral          codestral-2508                                   tools yes  33% via direct (legacy, pre-2026-09-09)
    plan       google           gemini-3.1-flash-lite              health x0.99  tools yes 100% via direct (legacy, pre-2026-09-09)
    plan-paid  google           gemini-3.6-flash                   health x0.75  tools yes 100% via direct (legacy, pre-2026-09-09)
    reasoning  nim              poolside/laguna-xs-2.1             health x0.97  tools yes 100% via direct (legacy, pre-2026-09-09)
    review     nim              poolside/laguna-xs-2.1             health x0.97  tools yes 100% via direct (legacy, pre-2026-09-09)

Both verdicts are shown when they differ, which is how `bulk` now reads: its head has no gateway verdict and
a voided `no` from the provider.

### The lanes were not disturbed

Nothing the proxy reads was touched: `config.yaml` mtime 2026-09-09 22:09, `strip_thinking.py` 2026-08-23,
litellm running since 22:09. **No reload was needed and none was taken** - `litellm-reload` would have
restarted the proxy under a working room for nothing. `llm-verify` at 00:08, all eleven aliases answered
(`code` 62.6s and `mistral` 39.3s are slow but alive; the rest under 12s).

`model-guard --dry-run` after the fixture swap, at its own 46k size, before its timer could act on it:

    code       ok  2.5s  (first answer was prose - not repeated, so it does not count)
    code       ok  2.5s  nvidia_nim/poolside/laguna-xs-2.1  tool call
    review     ok  3.4s  nvidia_nim/poolside/laguna-xs-2.1  tool call
    reasoning  ok  7.8s  nvidia_nim/poolside/laguna-xs-2.1  tool call
    plan       ok  2.6s  gemini/gemini-3.1-flash-lite       tool call
    usable: code, review, reasoning, plan

Probe cost: about 90 small requests all told, plus 8 at 46k for the guard's dry run and 24 at 4k for the
fixture comparison. One NIM 503 and one OpenRouter 429 were absorbed as "no verdict", not as failures.

Then the guard's own timer fired at 00:25 with the new fixture, unattended, and was allowed to:

    == reasoning (this pass's turn): dead 34.5s  HTTP 503
      escalating to a full sweep
      code       ok    7.9s  nvidia_nim/poolside/laguna-xs-2.1  tool call
      review     dead 75.1s  nvidia_nim/poolside/laguna-xs-2.1  timed out   (confirmed)
      reasoning  slow 47.3s  nvidia_nim/poolside/laguna-xs-2.1  tool call   (first answer was dead)
      plan       ok    1.9s  gemini/gemini-3.1-flash-lite       tool call
    usable: code, reasoning, plan

`guard.json` records `actions: []`; `providers.yaml` mtime is still 2026-09-09 20:43 and `config.yaml`
22:09, so no deny rule, no floor change, no replan. `review`'s timeout is NIM saturation, not the fixture:
the pre-patch rotation at 23:40 measured that same lane at `slow 72.8s tool call`, two seconds under the
75 s patience, and a `dead` verdict is counted as out of capacity rather than as a broken model. Three of
the four lanes made a well-formed call with the new fixture on the first unattended run.

### The timer takes the corrected path

`model-bench-refresh.service` runs `model-context-bench --from-config --stale 14 --limit 12 --tools-only`;
that file imports `tool_probe`, calls `measure_tools`, and carries fixture `edit_file(path,old_str,new_str)`.
All ten routes the live config can offer resolve to a gateway address, so no run of it falls back to the
direct call: `proxy:plan-fb1`, `proxy:fast-fb2`, `proxy:plan-paid-fb1`, `proxy:flash-lite-31`,
`proxy:bulk-fb1`, `proxy:codestral`, `proxy:code-was`, `proxy:plan-paid`, `proxy:byname`, `proxy:code-fb1`.
**It next fires Thu 2026-09-10 04:44:05 EEST** (`OnCalendar` 04:40 plus up to 600 s of randomised delay).

Note that it now costs about twice as many requests per route, because it measures both paths.

### What remains - why this is not in `done/`

The acceptance asks for a disagreement to be "impossible by construction". The constructions no longer
differ - one fixture, one judge, one prompt, one output ceiling, both through the proxy - but two probes of
the same model can still print different verdicts, for reasons that are not constructions:

1. **The prompt size still differs.** `model-guard` asks at 46,000 tokens (the measured median agent step);
   the bench asks at a few hundred. A model can behave differently at the two sizes, and that is a real
   property, not a defect - but it is also the last remaining way the two tools can contradict each other.
   Closing it means either the bench pays 46k per attempt (12 routes x ~8 attempts a night) or the guard
   drops to a size that no longer represents a room's step. That trade-off needs deciding, not guessing.
2. **The guard writes nothing to `bench-big.json`.** Its verdict lives in `guard.json`, so the fleet still
   holds two records of the same fact. One store, written by both, would make the acceptance literal - it
   needs a read-modify-write that cannot race the bench.
3. **A `proxy:byname` address does not get the hook's output floor.** `strip_thinking.async_pre_call_hook`
   raises `max_tokens` only for a name starting with an `AGENT_TIERS` prefix, and a deployment address is
   not one; the probe sends 16384 itself and records `tools_floor: probe` rather than `hook`. Same effective
   request, different mechanism. A tier-prefixed single-member alias per deployment, written by `model-plan`
   so it survives the timer, would close it - at the cost of ~10 more entries in `config.yaml` and the
   background health checks that come with them.
4. **120 of 180 records still have no gateway verdict**, and 19 of those are voided rather than measured.
   The refresh timer needs about a week of nights to work through the config; models outside the config stay
   at `unrouted` until the planner routes them.

### Found on the way, not fixed

`CLINE_API_KEY` is absent from `/etc/litellm/.env` and from the litellm process environment, so all three
cline deployments answer `500 ... Missing credentials. Please pass an api_key`. `plan` and `plan-paid`
survive because Gemini carries them, but three entries of the router are dead weight and one of them
(`plan-fb1`) is a lane's first fallback. Worth its own task.


### Owner decision, 2026-09-10: the guard stays at 46k

Item 1 above asked whether to keep `model-guard` measuring at 46,000 tokens (the measured median agent
step) or shrink it toward the bench's few hundred, to make the two tools' verdicts identical by
construction rather than merely close. **Decision: keep the guard at 46k.** The prompt size is a real
property of what a room actually sends, and a probe that no longer resembles a room's step would measure
something else - cheaper, and wrong for the reason this task exists.

**Consequence, stated plainly rather than left implicit:** the acceptance line's "impossible by
construction" clause is therefore not fully met, on purpose. A model can legitimately answer differently at
46k than at a few hundred tokens, and that gap is now an accepted, understood property rather than a defect
to eliminate - `tools_ok` (proxy path) and `tools_ok_direct` both exist precisely so this difference stays
visible instead of being averaged away. The file stays open on items 2 and 4, which are separate,
buildable work; item 3 carries its own cost question (see below) and is not part of this decision.

**Item 3 needs its own look before anyone builds it, for a reason tonight already established**: it
proposes "~10 more entries in `config.yaml` and the background health checks that come with them" - and
tonight's `rig-model-12` measured the gateway's own background health checks at 56% of the fleet's request
rows for negligible value, and turned them off. Adding ten new entries whose stated cost is "the background
health checks that come with them" runs against that same-night finding. Whoever picks up item 3 should
design it to not carry that cost, or bring the tradeoff back explicitly rather than building it as written.

**The "found on the way, not fixed" `CLINE_API_KEY` note above is stale** - `rig-model-14`, closed earlier
tonight, removed all three cline deployments (including `plan-fb1`, the lane's first fallback this note
worried about) through the same gate this file measured. No action needed here; noted so a future reader
doesn't re-open a closed finding.

## Execution log, 2026-09-10 15:45 - 16:30 EEST (LXC 104) - item 2 only

**Item 2 is closed: one store, written by both tools, and the write cannot lose the other writer's data.**
Items 3 and 4 are untouched and the file does not move to `done/` - see the end.

### The two write paths, as they were, before anything was touched

`model-context-bench`, lines 406-411 and 442-457 of the installed file:

    406     store = {}
    407     if os.path.exists(OUT):                      # OUT = "/etc/litellm/bench-big.json"
    408         try:
    409             store = json.load(io.open(OUT, encoding="utf-8"))
    410         except (OSError, ValueError):
    411             store = {}
            ...  the measurement loop: up to 12 routes x 2 paths x 4 attempts at a 90 s timeout
    442         key = "%s|%s" % (provider, model)
    443         previous = store.get(key) or {}
    453         store[key] = merge_record(previous, fresh)
    455     io.open(OUT, "w", encoding="utf-8").write(json.dumps(store, ensure_ascii=False, indent=1,
                                                                sort_keys=True))

`model-guard`, lines 587-605 - `guard.json` and nothing else:

    078 OUT = "/etc/litellm/guard.json"
    587 def write_state(state, rows, actions, paused_until, note, best):
    588     state.update({ ... "lanes": rows, "actions": actions, ... })
    604     io.open(OUT, "w", encoding="utf-8").write(json.dumps(state, ensure_ascii=False, indent=1))

So: one writer of the bench store, non-atomic, and holding a snapshot of the whole file taken *before* a
loop that can run for half an hour. That last part is the important one - a lock at write time alone would
not have been enough, because the snapshot itself is the stale thing.

### What was built

`tool_probe.py` - 484 -> 564 lines. `BENCH_STORE`, `BENCH_LOCK = /run/free-llm-bench-store.lock`,
`load_store`, `store_lock` (an `flock` waited for, not skipped - both critical sections are milliseconds
and a measurement that cost provider quota must not be thrown away because a file was busy) and
`update_store(mutate)`: take the lock, read the file *as it is at that instant*, mutate, `os.replace` after
`fsync`, mode preserved. It is now the only way either tool writes that file.

`model-context-bench` - 462 -> 466 lines. The up-front read is gone; the run collects `measured[key] =
fresh` and, at the end, `tool_probe.update_store` merges each measured key against the record on disk with
the same untouched `merge_record`. What is measured did not change; *when* `previous` is read did.

`model-guard` - 777 -> 878 lines. `GUARD_VERDICT` and `record_lane_verdicts(rows)`, called from
`write_state` so every path through the tool is covered (rotation, sweep, the cheap check while paused).
`guard.json` is written exactly as before - not migrated, not touched, still the guard's detailed record.

`model-plan` - 2775 -> 2784 lines. `tools_evidence` gained the third signal. No decision site was touched:
the six places that read `tools_ok` are byte-identical.

Patch scripts: `rig/.one-store-for-the-tool-verdict-{module,bench,guard,plan}.py`; evidence scripts
`rig/.one-store-for-the-tool-verdict-{race,preflight}.py`. Backups on the box:
`<tool>.bak-one-store-for-the-tool-verdict`, `bench-big.json.bak-one-store-for-the-tool-verdict`.
`config.yaml` was not edited by this work and `litellm-reload` was not called by it.

### The name: `tools_ok_guard`, and why a third key rather than a better second

`tools_ok` is the gateway at a few hundred tokens. `tools_ok_direct` is the provider's endpoint. The new
`tools_ok_guard` is the gateway on a *lane alias* at 46,000 tokens. Given the owner's decision above -
the guard stays at 46k because that is what a room sends - the three are three different questions, and a
single key would average away precisely the difference this task exists to expose. Beside it:
`tools_guard_note`, `tools_guard_lane`, `tools_guard_path` (`proxy:lane:<lane>`), `tools_guard_served`,
`tools_guard_tokens`, `tools_guard_seconds`, `tools_guard_fixture`, `tools_guard_when`, and
`tools_guard_last_error` for a pass that could not ask.

What is *not* written: a lane whose evidence is live traffic (it proves the lane answers, not that anything
called a tool), a row read back out of the state file from an earlier pass (`checked < STARTED`), and a
`dead` verdict - a timeout or a 429 is the provider's capacity, so it files `tools_guard_last_error` and
leaves any known verdict alone. That is `merge_record`'s own rule for the other two paths, applied here.

### They can genuinely overlap, so it is a lock and not an argument

    model-bench-refresh.timer    OnCalendar=*-*-* 04:40:00  RandomizedDelaySec=600  Persistent=true
    model-guard-sweep.timer      OnCalendar=*-*-* 04:55:00  Persistent=true
    model-guard.timer            OnUnitActiveSec=45min  AccuracySec=1min
    model-bench-refresh.service  TimeoutStartUSec=30min
    model-guard-sweep.service    TimeoutStartUSec=40min
    model-guard.service          TimeoutStartUSec=30min

The bench starts somewhere in 04:40..04:50 and is allowed 30 minutes; the sweep starts at 04:55, inside
that window; and the rotation fires every 45 minutes all day besides. Timing analysis was therefore not
available as an answer, so the fix was measured instead - `rig/.one-store-for-the-tool-verdict-race.py`,
against a copy of the real 184-record store, driving the real `update_store` and the real `merge_record`:

    == the old pattern: snapshot, measure 3 s, write back - a concurrent record is lost
       records 184 -> 185   keys that survived: ['race:bench']
    == the new pattern: both writers through update_store - both records survive
       records 184 -> 186   keys that survived: ['race:bench', 'race:guard']
    == the bench's own merge_record over a record carrying a guard verdict
       tools_ok        True
       tools_ok_direct True
       tools_ok_guard  True   (tool call via proxy:lane:code)
       the guard verdict survived a bench write

The first block is the bug that existed until today, reproduced deliberately: the guard's write lands while
the bench is measuring, and the bench's snapshot erases it.

### A real guard run landing in the store

The 16:19 timer fired unattended and wrote nothing, correctly:

    == code: 4 real calls in the last 40 min (0 failed) - no probe needed
    code is fine; review next pass

`bench-big.json` md5 was unchanged by that pass - a lane proven by live traffic is not tool-call evidence,
and the filter said so in production before anything else did. A room was running, so the rotation would
have kept taking that shortcut; one forced pass was taken instead (`model-guard --dry-run`, 16:23:09 -
16:24:30, four lanes at 46k, no deny, no floor change, no re-plan):

    == the agent lanes, asked a 46k-token question with tools (the full size, once a day)
      code       ok         2.8s  openrouter/inclusionai/ling-3.0-flash-fin:free tool call
      review     ok        11.7s  nvidia_nim/poolside/laguna-xs-2.1              tool call
      reasoning  ok        11.1s  nvidia_nim/poolside/laguna-xs-2.1              tool call
      plan       ok         6.9s  gemini/gemini-3.1-flash-lite                   tool call
      bench store: google|gemini-3.1-flash-lite tools_ok_guard=yes
      bench store: nim|poolside/laguna-xs-2.1 tools_ok_guard=yes
      bench store: openrouter|inclusionai/ling-3.0-flash-fin:free tools_ok_guard=yes

The record for `nim|poolside/laguna-xs-2.1`, before and after that pass - the whole diff, not a summary:

    records before/after: 184 184        new keys: []        lost keys: []
    records whose tools_ok/tools_ok_direct/tools_path/tools_rate changed: []
    records changed at all: 3
      nim|poolside/laguna-xs-2.1
        new fields: tools_ok_guard True, tools_guard_note "tool call",
                    tools_guard_path "proxy:lane:reasoning", tools_guard_served
                    "nvidia_nim/poolside/laguna-xs-2.1", tools_guard_tokens 46000,
                    tools_guard_seconds 11.1, tools_guard_lane "reasoning",
                    tools_guard_fixture "edit_file(path,old_str,new_str)", tools_guard_when "2026-09-10 16:24"
        altered   : {}
        removed   : []

### And a real bench write over it afterwards

`model-context-bench --tools-only nim:poolside/laguna-xs-2.1` at 16:25 - the same record the guard had just
written, through the new locked path:

    tool call: True  3/3                                            via proxy:code-fb2
        direct: True  1/2 - unstable (a different name: read_file)   via direct:nim
    wrote: /etc/litellm/bench-big.json (184 records, 1 measured this run)

    records 184 -> 184;  records changed: ['nim|poolside/laguna-xs-2.1']
    altered: tools_path direct (legacy, pre-2026-09-09) -> proxy:code-fb2
             tools_direct_path direct (legacy, pre-2026-09-09) -> direct:nim
             tools_direct_rate 1.0 -> 0.5,  tools_direct_note 3/3 -> 1/2 - unstable
             tools_fixture/tools_direct_fixture -> edit_file(path,old_str,new_str)
             last_checked/tools_when/tools_direct_when -> 2026-09-10 16:25,  tools_floor -> hook
    guard fields after the bench write: tools_ok_guard True, tools_guard_path proxy:lane:reasoning,
             tools_guard_note "tool call", tools_guard_tokens 46000  (all nine intact)

Both writers now own a set of fields on one record and neither reads or clears the other's.

### `model-plan --check` shows all three

    bulk       nim              nvidia/nemotron-3-super-120b-a12b     tools ?       (direct: yes) via not asked yet (legacy voided)
    code       openrouter-free  inclusionai/ling-3.0-flash-sante:free tools ?       (direct: yes) via not asked yet (legacy voided)
    fast       mistral          codestral-2508                        tools yes  33% via direct (legacy, pre-2026-09-09)
    plan       google           gemini-3.1-flash-lite   health x0.99  tools yes 100% via proxy:plan  guard yes@46k
    plan-paid  google           gemini-3.8-flash                      tools ?       (direct: yes) via direct (legacy, pre-2026-09-09)
    reasoning  nim              poolside/laguna-xs-2.1  health x0.98  tools yes 100% via direct (legacy, pre-2026-09-09)  guard yes@46k
    review     nim              poolside/laguna-xs-2.1  health x0.98  tools yes 100% via direct (legacy, pre-2026-09-09)  guard yes@46k

Three signals where three exist. `code` shows none because the guard's verdict is filed against
`ling-3.0-flash-fin:free`, the deployment that actually answered the lane, while the head the planner wrote
is `ling-3.0-flash-sante:free` - the column is honest about which model was asked rather than which one was
meant.

### Nothing already in the store was disturbed

    records                 184 -> 184        new keys 0        lost keys 0
    tools_ok         before True 62, None 122        after True 62, None 122
    tools_ok_direct  before True 65, False 16, None 103   after True 65, False 16, None 103
    tools_ok_guard   before None 184                  after True 3, None 181
    guard paths: proxy:lane:code 1, proxy:lane:plan 1, proxy:lane:reasoning 1

The only record whose existing fields moved at all is `nim|poolside/laguna-xs-2.1`, and only because the
bench was deliberately run on it above as proof; every value in that diff is a fresh measurement, quoted in
full. No `tools_ok` or `tools_ok_direct` verdict changed value anywhere in the file.

### The pre-flight earned its keep, and one failure quoted

`rig/.one-store-for-the-tool-verdict-preflight.py` runs `record_lane_verdicts` against a *copy* of the
store with fabricated rows, before letting the timer near it. It caught a real defect: three lanes can be
served by one deployment - today `poolside/laguna-xs-2.1` led `review` and `reasoning`, and on 2026-09-09
it led three - so one pass produces several verdicts for one store key, and the first version let the last
lane win. A `code ok tool call` was thrown away by a `reasoning` timeout on the same model:

    bench store: nim|poolside/laguna-xs-2.1 tools_ok_guard=unchanged (no answer to judge)

The rule is now explicit: a demonstrated call outranks prose (the model can call; that lane could not), and
both outrank no answer. Re-run after the fix, same rows:

    bench store: nim|poolside/laguna-xs-2.1 tools_ok_guard=yes

The guard patch also failed its own check once, verbatim, before anything was installed - the assertion
counted a substring that the helper's own `def` line also contains:

    Traceback (most recent call last):
      File "/root/.one-store-for-the-tool-verdict-guard.py", line 201, in <module>
        sys.exit(main())
                 ~~~~^^
      File "/root/.one-store-for-the-tool-verdict-guard.py", line 180, in main
        assert patched.count("record_lane_verdicts(rows)") == 1, "the call was not installed once"
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    AssertionError: the call was not installed once

Nothing was written by that run: the backup and the install both happen after every assertion, which is the
point of the order.

### Found on the way, not fixed

* **`point_agent_alias` ignores `--dry-run`.** The forced pass above recommended `code` instead of
  `review`, and the guard wrote `router_settings.model_group_alias.lane` and called `litellm-reload` -
  under `--dry-run`, which says "measure and report, change nothing". Every other action in the tool
  (`deny`, `set_floor`, `replan`) is gated; this one is not. litellm came back healthy
  (`ActiveEnterTimestamp=Thu 2026-09-10 16:24:18`, `Application startup complete` at 16:24:29, and the
  16:25 bench probe answered `3/3` straight through the gateway afterwards) and the move was the guard's
  own considered decision, not this patch's - but a
  dry run that restarts the proxy is a trap, and `config.yaml` mtime 16:24 is its footprint. Worth a task.
* **A clean `3/3` loses the "[answered by ...]" annotation.** `tool_probe.proxy_attempt` appends it when
  the router answers from a sibling of the group named, but `tool_probe.verdict` returns the bare rate when
  every attempt succeeds, so the note is dropped. Visible in the bench run above: the probe named
  `code-fb2` (a single-member group for `nvidia_nim/poolside/laguna-xs-2.1`) and
  `tools_served` recorded `openrouter/inclusionai/ling-3.0-flash-fin:free`. The verdict is filed under the
  key that was asked for while a different model answered; only `tools_served` says so. Small, real, and
  not this task's business.
* **`model-guard` writes the bench store under `--dry-run` too, deliberately.** It already wrote
  `guard.json` in that mode; recording a measurement that was actually taken is not a change to the fleet,
  and the flag guards repairs. Stated here rather than left to be discovered.

### Why this file still does not move to `done/`

Item 2 is done and proved. Item 1 was closed by the owner's decision above. **Items 3 and 4 remain, and
they are the reason the file stays open:** item 3 (a tier-prefixed alias per deployment, so a `proxy:byname`
probe gets the hook's output floor from the hook rather than from the probe) needs the cost decision the
note above demands, and item 4 (122 of 184 records still with no gateway verdict) is the refresh timer working
through the config over the coming week - four nights of it are still ahead. The acceptance line's
"impossible by construction" clause also remains deliberately unmet, per the owner's decision. Moving this
to `done/` would claim three things that are not true.

Not committed to git.

## Execution log, 2026-09-13 00:00 - 01:00 EEST (LXC 104) - the verdict was being filed under the wrong model

**The file closes here.** The verification this task asked for found one more way the measurement was
wrong, it is fixed and proved, item 3 is answered with evidence rather than built, and item 4's premise
turned out to be false - the part of it that is real work is spun out as `rig-model-27`.

### Verifying the fix found a live defect

Re-running the exact disagreement case, `nemotron-3-super-120b-a12b`, at 00:04:

    model-context-bench --tools-only nim:nvidia/nemotron-3-super-120b-a12b
      tool call: True  3/3    via proxy:review-fb2
    the record it wrote:
      tools_ok      true
      tools_path    proxy:review-fb2
      tools_served  openai/deepseek-v4.1-flash      <- a different model answered

A `3/3` was filed under nemotron that `deepseek-v4.1-flash` earned. The mechanism, read out of the live
config rather than guessed - `router_settings.model_group_alias`, 42 names, among them:

    code-fb1: code    code-fb2: code    plan-fb1: plan      plan-fb2: plan
    review-fb1: review  review-fb2: review  reasoning-fb2: reasoning  reasoning-fb3: reasoning

LiteLLM rewrites a name through `model_group_alias` *before* it routes. `tool_probe.proxy_address` prefers
a single-member group whose name the hook recognises as an agent lane - and every `<lane>-fbN` name is
exactly that. So the probe's **most preferred rung was the one rung that cannot reach the deployment it
names**. nemotron's only single-member group is `review-fb2`, so every gateway measurement of it went to
the `review` lane instead. This is the same disease the task was opened for, one layer further in: a
verdict measured somewhere other than where it is filed.

It was not one record. Auditing the store against the alias map, 2026-09-13 00:20 - **3 of the 12
gateway-measured records carried a verdict a different model produced**:

    nim|poolside/laguna-xs-2.1                     true via proxy:code-fb2
        answered by openrouter/inclusionai/ling-3.0-flash-fin:free
    openrouter|inclusionai/ling-3.0-flash-vl:free  true via proxy:code-fb2
        answered by nvidia_nim/nvidia/nemotron-3-super-120b-a12b
    openrouter|poolside/laguna-xs-2.1:free         true via proxy:code-fb1
        answered by nvidia_nim/poolside/laguna-xs-2.1

Each is a `true` that could put a model at the head of a tool-requiring lane on another model's evidence.

### What was changed

`rig/.a-verdict-from-the-model-we-asked-about.py`, two edits, because one alone is not enough:

* **A.** `tool_probe.group_aliases()` reads `router_settings.model_group_alias`; `proxy_address` refuses a
  group name the router rewrites. nemotron then falls to rung 3, `proxy:byname`, which the 2026-09-09
  measurement above proved reaches the deployment itself. Without this the deployment becomes
  unmeasurable, not merely honest.
* **B.** `model-context-bench.measure_tools` compares the model that actually answered against the model it
  asked about and voids the gateway verdict when they differ. An alias rewrite is not the only way a
  sibling can answer - a 429 falls through the group's fallback chain once the request is already in
  flight - and no address-picking rule can prevent that. `None` is "could not ask about this one", which
  `merge_record` already files as `tools_last_error` while leaving what is known alone.

`rig/.a-verdict-from-the-model-we-asked-about-void.py` voided the three, through `update_store`'s lock, and
they were re-measured through the corrected path. Backups on the box:
`tool_probe.py.bak-a-verdict-from-the-model-we-asked-about`,
`model-context-bench.bak-a-verdict-from-the-model-we-asked-about`,
`bench-big.json.bak-a-verdict-from-the-model-we-asked-about`. Both scripts are idempotent; the second run
printed `already present` for all three edits and changed nothing.

`config.yaml` was not edited (mtime still 2026-09-12 23:53:13) and `litellm-reload` was not called -
litellm has been up since 23:53:14 throughout. `model-plan` was not touched.

### The disagreement case, re-measured - all three paths now agree

    nim|nvidia/nemotron-3-super-120b-a12b, 2026-09-13 00:13
      tools_ok        true  3/3  via proxy:byname
        tools_served  nvidia_nim/nvidia/nemotron-3-super-120b-a12b     <- the model it is filed under
      tools_ok_guard  true       via proxy:lane:code  46000 tokens, 24.4s
        tools_guard_served nvidia_nim/nvidia/nemotron-3-super-120b-a12b
      tools_ok_direct true  3/3  via direct:nim

The guard's verdict is on the **`code` lane** - the very lane from the evidence line at the top of this
file, where on 2026-09-09 the proxy said `tool call` and the direct probe said `no call, only text` three
times. `model-plan --check` now prints:

    code   nim   nvidia/nemotron-3-super-120b-a12b   tools yes 100% via proxy:byname   guard yes@46k

Two independent gateway measurements, at a few hundred tokens and at 46,000, agreeing, each naming the
path it came from. The first attempt at 00:09 timed out at NIM and recorded `tools_ok: None`, leaving the
known verdict alone - the withholding rule working unattended before the successful re-measure at 00:13.

Store-wide, after the void and the re-measurements:

    gateway-measured records   12 (3 misattributed)  ->  13 (0 misattributed)
    every one now: tools_served matches the key it is filed under

### Item 3 is answered, not built - the measurement argues against it

Item 3 proposed "a tier-prefixed single-member alias per deployment, written by `model-plan`, so a
`proxy:byname` probe gets the hook's output floor from the hook rather than from the probe". Tonight
measured what such a name actually does: `review-fb2` **is** a tier-prefixed single-member group written
by `model-plan`, and naming it reached the `review` lane's head rather than its own member. Building ten
more of them would multiply the misattribution just removed, on top of the background health-check cost
`rig-model-12` measured and turned off. `tools_floor: probe` vs `hook` records the difference honestly and
the request is the same size either way. **Item 3 should not be built as written.**

### Item 4's premise was false: the timer cannot work through the config

Item 4 said the refresh timer "needs about a week of nights to work through the config". Measured instead
of assumed. `model-bench-refresh.service` runs
`model-context-bench --from-config --stale 14 --limit 12 --tools-only`, and:

    routes routes_from_config() can offer   11   (tier primaries and fb1/fb2 only)
    records in the store                   188
    records the timer can ever pick         10
    records it can NEVER pick              177
    legacy-path records                    112   of which reachable 7, unreachable 105

Three consecutive unattended nights drained **2, 1 and 2** routes - not twelve - because `--stale 14`
filters what is left. And the staleness clock is `last_checked`, which any run resets, including a
`--tools-only` run that writes no gateway verdict: `mistral|codestral-2508` still carries
`direct (legacy, pre-2026-09-09)` and is skipped as "fresh" at age 7.

**So: the existing records do not refresh naturally, and the answer to "one-time re-measurement or wait"
is neither, as posed.** Of the 112 legacy records, 105 have no gateway address at all - they are not
deployments, so `unrouted` is the honest verdict and the direct call is the only measurement possible for
them; that is the "candidate not yet deployed" case, working as designed. The 7 that are reachable, plus
the lane heads, are real work the timer will not do. Four lane heads that led a lane on a legacy or absent
verdict were therefore measured by hand tonight:

    nim:z-ai/glm-5.3-flash            true 3/3 via proxy:plan-paid-fb2  (bulk and fast head)
    opencode-go:qwen3.8-max           true 3/3 via proxy:plan-paid-fb3  (plan-paid head)
    opencode-go:deepseek-v4.1-flash   true 3/3 via proxy:plan-paid-fb5  (reasoning head)
    openrouter-free:poolside/laguna-s-2.1:free   unrouted - it heads `review` but is in no deployment

The remainder - widening what the timer can reach - is a scope and cost decision, not a bug fix, and is
`rig-model-27`.

### The lanes were not disturbed

`llm-verify` before (00:02) and after (00:31): all thirteen aliases answered both times, same set. litellm
failure classes in the journal, 22:00-00:08 versus 00:08-onward:

    before  HTTPException 60, RateLimitError 58, BadRequestError 57, OpenAIException 54,
            MaskedHTTPStatusError 36, ValueError 16, geminiException 16, OpenrouterException 13, ...
    after   ValueError 4, MaskedHTTPStatusError 4

A strict subset - no new failure class. Probe cost: about 60 small requests. `model-guard` was modified at
00:11 by a *different* task (`rig-model-21`, its own backup `model-guard.bak-gateway-automation-was-flapping`)
running concurrently on the same box; it is not part of this change and is not in this commit.

### Acceptance

`tools_ok` for a routed deployment is measured through the gateway, on an address that reaches that
deployment, and a verdict that another model produced is now refused rather than filed. `--check` prints
the path behind every verdict. The 46k-versus-small-prompt gap remains deliberately open per the owner's
decision of 2026-09-10, recorded above as an understood property rather than a defect. Items 1 and 2 were
closed earlier; item 3 is answered with evidence against building it; item 4's real remainder is
`rig-model-27`.
