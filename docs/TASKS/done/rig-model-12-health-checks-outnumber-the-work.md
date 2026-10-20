---
id: rig-model-12-health-checks-outnumber-the-work
project: free-llm
source: measurement
severity: major
evidence:
  - "2026-09-10 00:20, `LiteLLM_SpendLogs` over the last 24 h grouped by key alias: `litellm-internal-health-check` 2630 rows, `oh-telegram-…` (the bridge, the panel, the MCP and every room together) 1286 rows, one unnamed key 405 rows - the proxy's own health check is 61% of every request the fleet made"
  - "`general_settings` in `/etc/litellm/config.yaml`: `background_health_checks: true`, `health_check_interval: 900`; `model_list` holds 68 deployments, so a full cycle every 15 minutes is 6528 requests a day if each answers once"
  - "they are real completions, not pings: they carry a cost (`usd 0.005702` over the day) and they are logged like any other call"
  - "the check touched 37 distinct models in 24 h; the fleet actually used 51"
  - "on top of this the host runs its own health tooling on timers: `model-health` every 10 min, `model-refusals` every 10 min, `model-guard` every 15 min, `model-repair` hourly, `model-widen` and `model-bench-refresh` nightly"
acceptance: "the requests spent on liveness are a minority of the fleet's traffic and no lane's rpm is consumed by a check while a room is running: one mechanism owns liveness, its cost is measured before and after in rows per 24 h, and `model-plan --check` still knows which deployments are dead"
generated_by: measurement
---

# Two thirds of the fleet's requests ask whether the fleet is alive

The lanes are built out of free providers that allow **one to five requests a minute**. Against that,
`background_health_checks` asks all 68 deployments the same question four times an hour, with a real
completion each time. Measured over the last day: 2630 such requests against 1286 from everything that was
actually doing work - the rooms, the bridge, the panel, the MCP, put together.

So the answer to "why does `code` answer 429 while a room is running" now has a candidate that is not the
room and not the provider: **we are the other caller.** That is the connection to
`rig-model-04-more-free-capacity`, which reads today as a shortage of providers; part of it may be a
shortage we manufacture on a 15-minute timer.

## Why this went unnoticed

The rows are cheap in money (half a cent a day) and expensive in *permission* - and only the second one
runs out. Nothing on the dashboard separates a health request from a real one, so the spend page shows a
quiet fleet while two thirds of the requests belong to a mechanism nobody asked about.

## What to measure before changing anything

1. How many of a lane's 429s fall inside the check's window. The check's rows and the refusals are in the
   same table with timestamps; if they do not correlate, the cost is money-only and the urgency drops.
2. What each of the six local timers actually establishes, side by side with the proxy's check. `model-guard`
   asks a real question (does this deployment answer 46k tokens with a tool call); the proxy's check asks
   the weakest possible one. Two mechanisms answering the same weak question is the duplication to remove -
   not the one that answers a strong question.
3. Whether the router needs the check at all here: `enable_health_check_routing` is already `false`, so the
   result is not steering traffic. If nothing reads it, the whole 2630 rows buy a dashboard colour.

## What to do

* Decide which mechanism owns liveness. The local timers know about baskets, pauses and allowances; the
  proxy's check does not. That points at turning `background_health_checks` off (or its interval far up)
  and letting `model-health` be the one voice - but measure step 3 first, because the routing page may read
  the proxy's own health endpoint.
* Whatever is kept must skip a provider whose allowance is spent or paused, and must not run against a lane
  while a room holds it. A liveness probe that consumes the last request of the minute is worse than no
  probe.
* Print the split on the routing page: requests by purpose (work / liveness / bench), so this cannot drift
  back unseen.

## Execution log 2026-09-10

The switch was flipped at 00:54 by a predecessor whose connection dropped before it reported anything. The
three measurements this file demanded **were** in fact made - they are in the docstring of
`rig/.liveness-one-voice.py`, the script that flipped it - and they were re-derived here independently, on
different join keys, before deciding whether the change stood. Both passes agree.

### 1. Do a lane's 429s fall inside the check's window? **No.**

First, a warning about the obvious query, because it produces a confident lie. The two kinds of row do
**not** name models in the same namespace: liveness rows carry the bare upstream id (`qwen3:8b`,
`inclusionai/ling-3.0-flash-fin:free`), work rows carry the LiteLLM id (`gemini/gemini-3.1-flash-lite`).
`model_id` is empty on **all 3099** liveness rows. So a same-`model` join returns zero matches for *every*
group, controls included - which reads like "no correlation" and is really "no join":

```
-- M1.7 do the two kinds ever name the same model at all?
 liveness_models | other_models | shared_models
-----------------+--------------+---------------
              38 |           53 |             0
```

`api_base` is filled on all 3099 liveness rows and is the actual rpm-allowance boundary, so the test was
run on that, and on the normalised model id as a second opinion. Framed as case-control - a 429 is the
case, a success on the same lane the control - so time-of-day traffic cannot fake the result:

```
-- M1.12 case-control on api_base (the rpm allowance boundary)
      group_       | testable_rows | endpoint_60s | pct_ep60 | endpoint_120s | pct_ep120
-------------------+---------------+--------------+----------+---------------+-----------
 success (control) |          1290 |           91 |      7.1 |           208 |      16.1
 429 (case)        |            92 |            3 |      3.3 |             5 |       5.4
 other failure     |            82 |            2 |      2.4 |             5 |       6.1

-- M1.13 the null hypothesis: share of the 24 h inside a 60 s post-check window, per endpoint
 endpoints | avg_pct_of_24h_covered | min_pct | max_pct
-----------+------------------------+---------+---------
        17 |                    3.8 |     0.1 |     5.9

-- M1.15 same-normalised-model, all 384 refusals, restricted to models the check actually probed
      group_       | rows | on_a_probed_model | within_60s | pct_60s_of_probed | pct_300s_of_probed
-------------------+------+-------------------+------------+-------------------+--------------------
 success (control) | 1290 |               354 |         35 |               9.9 |               35.3
 429 (case)        |  384 |               345 |         26 |               7.5 |               23.5
```

Every framing points the same way and it is the opposite of the hypothesis: the exposure baseline is 3.8%,
the 429s sit at 3.3% (at or below chance) and the **successes** sit at 7.1% (above it). A request that
succeeded was 2.2x more likely than a refused one to fall in the 60 s after a check on the same endpoint;
at 120 s, 16.1% against 5.4%. So **the check is not why a room gets 429**, and the sentence in this file's
own opening - "we are the other caller" - is disproved. `rig-model-04-more-free-capacity` cannot be
explained by the health check and keeps its full weight.

Where the refusals actually were: 332 of 386 (86%) on the `plan` lane, whose head and first fallback were
the three dead deployments of `rig-model-14`.

```
-- M1.14 which lanes were refused, and did a check precede them?
     lane      |                    api_base                    | r429 | inside_60s
---------------+------------------------------------------------+------+------------
 plan          |                                                |  292 |          0
 plan          | https://api.cline.bot/api/v1                   |   40 |          0
 reasoning-fb1 | https://openrouter.ai/api/v1/chat/completions   |   25 |          2
```

The cost was real, but it was not rpm-in-the-rooms - it was **request permission on small allowances, and
requests spent on models nobody uses**:

```
-- M2.2 the whole day: rows vs prompt tokens (24 h to the switch)
 purpose  | rows | pct_of_rows | prompt_tokens | pct_of_prompt_tokens |   usd
----------+------+-------------+---------------+----------------------+----------
 liveness | 3298 |        56.3 |         86043 |                 0.10 | 0.005997
 work     | 2052 |        35.0 |      81748911 |                96.56 | 0.259086
 bench    |  508 |         8.7 |       2822259 |                 3.33 | 0.000982

-- M2.3 liveness requests aimed at models that did no work at all that day
 models_probed | probed_but_never_used | liveness_reqs_total | on_unused_models | pct_wasted
---------------+-----------------------+---------------------+------------------+------------
            37 |                    21 |                3298 |             1787 |       54.2
```

56.3% of the fleet's **rows** and 0.10% of its **prompt tokens**; 54.2% of those rows aimed at 21 models
with zero work behind them. And `providers.yaml` sets `model_capacity: gemini-3.5-flash: 20` a day - the
check spent **23** requests on it, more than the whole day's allowance, with **0** work requests behind it.
That is the honest cost: not the rooms' 429s, but two small allowances consumed entirely by liveness.

### 2. What each local timer establishes, beside the proxy's check

Corrections to this file's own evidence line first, from `systemctl list-timers`: `model-guard` is
`OnUnitActiveSec=45min` (not 15) and `model-repair` is `2h` (not hourly).

```
### model-health        outbound HTTP: 0   reads SpendLogs: yes   pause/allowance refs: 14
### model-refusals      outbound HTTP: 1   reads SpendLogs: yes   pause/allowance refs:  3
### model-guard         outbound HTTP: 1   reads SpendLogs: yes   pause/allowance refs: 30   room refs: 15
### model-repair        outbound HTTP: 2   reads SpendLogs: yes   pause/allowance refs:  8   room refs:  5
### model-widen         outbound HTTP: 0   (nightly, via model-context-bench)
### model-context-bench outbound HTTP: 1   (nightly)
```

The decisive number is the first one. **`model-health` sends nothing at all** - verified as an absence of
capability, not an absence of calls: its complete import list is `argparse, io, json, math, os, re,
subprocess, sys, time`. No `urllib`, no `socket`, no HTTP client. It derives every verdict from the spend
log, and it *excludes* the proxy's own rows while doing it
(`model-health:266  and coalesce(metadata->>'user_api_key_alias','') <> 'litellm-internal-health-check'`).
So the mechanism that now owns liveness costs zero upstream requests, and the proxy's check was never even
an input to it.

The probing tools ask questions an agent's answer depends on (a 46k-token request answered with a tool
call, in 20 s); the proxy's check asked whether a one-token prompt comes back, of all 68 deployments, four
times an hour. That is the duplication this file wanted removed, and it is the weak question that went.

### 3. Does anything read the result? **No. Nothing.**

Searched `free-llm`, `free-llm-core`, `kontrl`, `vicus`, `mua-bot` in full for `health/readiness`,
`health/liveliness`, `/health`, `background_health_checks`, `health_check_interval`, `healthy_endpoints`,
`unhealthy_endpoints`, `enable_health_check_routing`, `health_check_details`,
`litellm-internal-health-check`, `LiteLLM_HealthCheckTable`, `active/callbacks`.

* `healthy_endpoints`, `unhealthy_endpoints`, `health_check_details`, `LiteLLM_HealthCheckTable`: **prose
  only**, in one file, and that file is the note explaining the problem. No code parses the `/health`
  response shape and no code reads the table.
* Every real consumer asks **`/health/readiness`** and takes either the HTTP status code or `status` +
  `db`: the panel's dashboard block (`review-server:3285-3289`), `litellm-reload:75,175`,
  `.install-gateway-watch.py:52,119-131`, `install.sh:311,385`, `install.ps1:76`. That endpoint reports
  the proxy's own process and DB and is **independent of this setting**.
* The router does not steer on it: `enable_health_check_routing: false`.
* The panel's **routing page never touches the proxy**. Its `routes` block fetches `/api/dash/routes`,
  which `dash_routes()` serves from `health.json` - the file `model-health` writes.
* MCP servers and the Telegram bridge: no calls at all. `bridge.py`'s `host_health` is host RAM.

`/health` was returning `{healthy_endpoints: 39, unhealthy_endpoints: 29}` to nobody.

### The decision, and where it rests

Answer 1 came back **negative**, so the change is **not** justified on the grounds this file opened with,
and that is stated plainly rather than glossed. It rests on answer 3 plus two measurements:

* nothing reads the result - the 3298 rows bought a dashboard colour that no dashboard shows;
* liveness was 56.3% of the fleet's requests, which fails this file's own acceptance line outright;
* and it burned more than a full day's allowance of `gemini-3.5-flash` with no work behind it.

So the switch **stays off**. `health_check_interval: 900` is deliberately left in place: it is inert while
the checks are off and it is the number that says what would resume if anyone turned them back on.

### Cost before and after, in rows per 24 h

```
-- BEFORE, the 24 h to the switch (2026-09-08 21:54:46 -> 2026-09-09 21:54:46 UTC)
        window_         | purpose  | rows | rows_per_hour | r429 |   usd
------------------------+----------+------+---------------+------+----------
 BEFORE (24h to switch) | liveness | 3298 |         138.0 |    0 | 0.005997
 BEFORE (24h to switch) | work     | 2052 |          90.4 |  418 | 0.259086
 BEFORE (24h to switch) | bench    |  508 |          21.4 |   18 | 0.000982

-- AFTER, the switch to 2026-09-09 23:23 UTC
 purpose | rows | pct  | r429 | r500 | prompt_tokens |   usd
---------+------+------+------+------+---------------+----------
 bench   |   62 | 89.9 |    0 |    0 |         39334 | 0.000000
 work    |    7 | 10.1 |    0 |    0 |             0 | 0.000000

 elapsed  | hours | rows_after | liveness_after | liveness_per_24h_projected
----------+-------+------------+----------------+----------------------------
 01:28:15 |  1.47 |         69 |              0 |                          0
```

**3298 liveness rows per 24 h -> 0.** Liveness went from 56.3% of the fleet's traffic to 0%. The last
liveness row in the table is `2026-09-09 21:49:41`, four minutes before the restart. Honest caveat: the
"after" window is 1.47 h of light traffic, so the *work* and *bench* shares in it are not a 24 h picture -
but the liveness zero is definitive, because the mechanism is switched off rather than merely quiet.

### The guards the surviving mechanisms carry

The clause "must skip a provider whose allowance is spent or paused, and must not run against a lane while
a room holds it" holds for what is left, and the one mechanism that satisfied *neither* is the one removed:
the proxy's check knew nothing about baskets, pauses or rooms.

* **`model-health`** - probes nothing, so both clauses hold trivially. Proven by its import list above.
* **`model-guard`** - the room guard is enforced, not merely intended (`model-guard:473-481`):

```
    good, bad, avg, served = live_traffic(lane)
    if good >= 2 and good > bad:
        ...
        say("== %s: %d real calls in the last %d min (%d failed) - no probe needed" ...)
        return rows, lane
```

  Its own comment at :431 - *"Free, and better evidence than a probe: a lane carrying a room's steps is
  answering by definition"* - and at :174 - *"the probes themselves compete with the rooms for the same
  provider allowance"*. On allowances, :34: *"A 429 is not a broken model. It is a spent allowance, so it
  never produces a deny - it produces waiting."* It also asks **one** lane per pass, by rotation.
* **`model-repair`** - has its own `live_traffic(alias)` (:199) and `cooling()` (:232-249, :618-620), which
  skips a tier while `model-guard`'s pause for a spent allowance is still running.
* **`model-refusals`** - probes only routes that are already **denied**, to lift the deny. A denied route
  is carrying no room's work, so its padded probe cannot take a request from one.

### `model-plan --check` still knows what is dead

It never read the proxy's verdict: `model-plan:590  HEALTH_FILE = "/etc/litellm/health.json"`, written by
`model-health` (mtime tracked the 10-minute timer through this work). `--check` prints it and exits 0:

```
  bulk         nim              nvidia/nemotron-3-super-120b-a12b   health x0.98   tools ?
  code         openrouter-free  inclusionai/ling-3.0-flash-fin:free health x0.98   tools yes   33%
  plan         google           gemini-3.1-flash-lite               health x0.99   tools yes  100%
  plan-paid    google           gemini-3.6-flash                    health x0.78   tools yes  100%
  reasoning    nim              poolside/laguna-xs-2.1              health x0.97   tools yes  100%
```

### Requests by purpose, printable

`model-health` now prints the split and carries it in `health.json` (version stays 2, so the panel's
`HEALTH_VERSION = 2` check still passes - a new key is additive):

```
=== requests in the last 24 h, by purpose (work / liveness / bench)
  work        1535 rows  30.0%  ok   895  failed   640  429   368    80062439 tokens  usd 0.259086
  liveness    3099 rows  60.5%  ok  3099  failed     0  429     0      172206 tokens  usd 0.005964
  bench        489 rows   9.5%  ok   395  failed    94  429    12     2666048 tokens  usd 0.000982
  [!!] liveness is the largest share of the fleet's traffic - one mechanism too many is asking whether
       we are alive
```

## What remains 2026-09-10

The acceptance line is met on every clause. This file stays **open** for the last bullet of "What to do",
which the acceptance line does not name but which is the part that stops the drift returning:

1. **The panel's routing page does not render the split.** `health.json` now carries a `purposes` block,
   but `dash_routes()` (`devtools-stacks/host-scripts/review-server:2358+`) reads only `raw["routes"]` and
   drops it. A panel-side change, on the panel host - it belongs with `rig-panel-07-settings-surface`.
2. **`model-health` has no notification path.** `grep -nE "NOTIFY_MARKS|rig-notify|notify"
   /usr/local/bin/model-health` returns **nothing**, so the `[!!]` line above reaches only the journal.
   Deliberately not added here: it runs every 10 minutes, and an unmeasured notifier on that period is how
   `model-daily-cap.bak-storm` earned its name. It needs a threshold and a cooldown, measured first.

Until one of those lands, the split is printable but unseen - which is the condition this file was written
about, one layer up.

## Execution log 2026-09-10, item 2: `model-health` gets a notification path

Route used throughout: `ssh -o BatchMode=yes root@192.168.1.152 "pct exec 104 -- <command>"`, gateway is
LXC 104 (`openwebui`). Item 1 (the panel's `dash_routes()`) was **not** touched - no edit to
`devtools-stacks/host-scripts/review-server` or `panel.js`, per the boundary this was given.

### 1. How often the condition has actually fired

```
$ journalctl -u model-health --since '-7 days' | grep -c '[!!]'
64
```

The `[!!]` line (`say_purposes`, `model-health:365`) is brand new - `say_purposes` was deployed at
`2026-09-10 00:56:13` (the file's own mtime, and the first matching journal line). Every tick since then
through the moment this was measured (`11:48:13`, 64 ticks at the timer's ten-minute cadence) has printed
it - not a fraction, not a burst: **100% of ticks since the feature existed**, each with a different set of
numbers behind the same verdict (rows, percentages and tokens drift a little every run). That is the
measurement this task demanded before writing a threshold: the condition (`liveness share > work share` of
the trailing 24h, already computed and already gated by `say_purposes` itself) does not flap - it is one
long episode, draining as the pre-switch liveness rows (`rig-model-12`'s own earlier work, the
`background_health_checks` switch flipped ~2026-09-09 23:23) age out of the 24h window. It will not clear
until roughly switch-time-plus-24h tonight. So the number that mattered was not "how big a threshold" -
`liveness > work` is already a real, evidence-based threshold, established and measured earlier in this
same file - it was "does this condition repeat every tick", and the answer is yes, which is exactly the
shape that turns a naive notifier into a storm.

### 2. What `model-daily-cap.bak-storm` actually shows - a correction to this task's own framing

Read `/usr/local/bin/model-daily-cap.bak-storm` (465 lines) against the live `/usr/local/bin/model-daily-cap`
(653 lines) before writing anything, as instructed. The literal finding does **not** match the framing this
task opened with ("a notifier with no threshold or cooldown firing every cycle"), and that is worth stating
plainly rather than quietly substituting the correct story for the assumed one:

* `grep -inE 'notify|telegram|alert|send|message|bot|chat_id|cooldown|threshold' model-daily-cap.bak-storm`
  returns **nothing** - `.bak-storm` has no notification code at all, sent or otherwise.
* The name is this rig's ordinary backup convention (`.bak-<slug>` = the file as it was immediately before
  the `<slug>` patch installed): `/opt/data/cloud/mega/Domains/free-llm/rig/.refusal-storm-rule.py` is the
  patch, its own `TOOL + ".bak-storm"` line is where the name comes from, and its docstring is the real
  incident - `nemotron-3-ultra:550b-a55b:free` alone drew 3,173 failures against 630 successes in a day
  because the watchdog kept re-probing a model whose **daily window** was spent (OpenRouter's per-account
  free tier, not a per-model count LiteLLM could see), 3,803 checks wasted on a model with no documented
  ceiling to compare against.
* The guard that patch added, `refusal_storms()` (`model-daily-cap:255-278`), is a genuine
  threshold-before-acting precedent, just for *parking a model*, not for notifying: `STORM_FAILURES = 200`
  and `STORM_SUCCESS_SHARE = 0.10`, with the comment this task's spirit is closest to - "the threshold is
  deliberately high. A handful of 429s inside a minute is a burst … parking on that would empty the chains
  every busy hour."
* The backup that *is* about a notifier is a different one, `model-daily-cap.bak-speak`, immediately before
  `/opt/data/cloud/mega/Domains/free-llm/rig/.guards-speak.py` wired `rig-notify` into `model-daily-cap`,
  `model-guard`, `model-repair` and `model-refusals`. Its docstring is where the real cooldown precedent
  lives: *"`rig-notify` itself drops an identical text inside half an hour, so a guard on a 15-minute timer
  finding the same thing twice does not say it twice."*

So the missing guard this task pointed at is real, just filed under the neighbouring incident. The concrete
lesson carried forward from both: park (or notify) only past a count that survives a busy hour, and do not
lean on exact-text matching alone when the text itself is not stable.

### 3. Whether `rig-notify` already has a cooldown - yes, and why it is not enough by itself here

`/usr/local/bin/rig-notify` (line ~24-52): `REPEAT_AFTER = 1800`, state at `/var/lib/rig-notify/sent.json`,
keyed by `sha256(text)[:16]`, entries older than 24h pruned. Confirmed working:

```
$ pct exec 104 -- /usr/local/bin/rig-notify --self-test
  119390833        delivered
  -1004363991898   delivered
```

This is a real cooldown, but it dedupes on **exact text**. `say_purposes`'s line carries live counts that
move every run (measured above: 64 ticks, 64 different numbers behind the same verdict), so piping that
text to `rig-notify` as-is would send a "new" message almost every ten minutes for the length of the
episode - the same failure shape as item 2 warned about, just arriving through the text instead of through
a missing count. `model-health` therefore keeps its own state file,
`/var/lib/model-health/notify-state.json` (`{"bad": bool, "when": epoch, "detail": str}`), and calls
`rig-notify` only when `bad` differs from the last run - the same "message on the way in, message on the
way out, silence means healthy" shape as `/usr/local/bin/rig-gateway-watch` on the hypervisor
(`/var/lib/rig-gateway-watch/state.json`), reused rather than reinvented.

### What was built

Patch script: `free-llm/rig/.health-notify.py` (idempotent - checks for `def notify_purposes(` first,
`ast.parse`s the result before writing, backs up to `model-health.bak-health-notify`, writes through a
`.tmp` + `fsync` + `os.replace`). Carried to the gateway by `scp` to the hypervisor, `pct push` into 104,
run with `python3` there. Adds two things to `/usr/local/bin/model-health`, no other file touched:

* `notify_purposes(purposes)` - reads the same `liveness`/`work` shares `say_purposes` already computed,
  compares `bad = liveness > work` against `/var/lib/model-health/notify-state.json`, and only on a change
  calls `subprocess.run(["/usr/local/bin/rig-notify", "--quiet", text], ...)` - by path, `--quiet`, exactly
  the way `model-daily-cap`/`model-guard`/`model-repair`/`model-refusals` already call it, so the token is
  read by `rig-notify` from `/etc/litellm/.env` on this host at call time and is never handled or written
  by this script.
* one call site, `notify_purposes(out.get("purposes") or {})`, placed after `write_atomic(out)` in `main()`
  - past the point `--print` (`args.show`) already returns, so a dry run stays silent the way every other
  guard's notifier does.

```
$ diff model-health.bak-health-notify model-health
367a368,418
> NOTIFY_STATE = "/var/lib/model-health/notify-state.json"
> def _read_notify_state(): ...
> def _write_notify_state(data): ...   # tmp + fsync + os.replace, same discipline as write_atomic
> def notify_purposes(purposes): ...
617a669
>     notify_purposes(out.get("purposes") or {})
```

### Proof: loud once on the real, currently-bad fleet

No state file existed yet, and the real condition has been bad on every tick since 00:56. First real run:

```
$ pct exec 104 -- /usr/local/bin/model-health | tail -3
  liveness    1470 rows  60.0%  ok  1470  failed     0  429     0       81007 tokens  usd 0.001969
  [!!] liveness is the largest share of the fleet's traffic - one mechanism too many is asking whether we are alive
  written: /etc/litellm/health.json (37 routes, version 2)

$ cat /var/lib/model-health/notify-state.json
{"bad": true, "when": 1789030464, "detail": "liveness 60.0% vs work 22.4% of the last 24h"}

$ python3 -c "... entries in rig-notify's sent.json updated in the last 5 min ..."
{'f2a7747438c64619': 1789030463.8467786}
```

One `rig-notify` call, matching the state write within the same second.

### Proof: quiet across three more ticks of the same bad state

```
$ for i in 1 2 3; do pct exec 104 -- /usr/local/bin/model-health | grep -E '\[!!\]|written'; done
  [!!] liveness is the largest share of the fleet's traffic ...   (x3, written each time)

notify-state.json "when" after each: 1789030464, 1789030464, 1789030464   # unchanged
rig-notify sent.json entries touched in the last 60s after each: ['f2a7747438c64619']   # same one, no new entry
```

`health.json` is rewritten every tick as before (that part of `model-health` is untouched); the Telegram
side sent exactly once.

### Proof: quiet-then-loud on the other edge, forced (the real fleet will not clear until tonight)

Loaded the *installed* `/usr/local/bin/model-health` as a module (`importlib.machinery.SourceFileLoader`)
and called the real `notify_purposes` with synthetic `purposes` dicts, so this exercises the deployed code,
not a re-implementation:

```
before (true production state): {'bad': True, 'when': 1789030464, ...}

forced GOOD (liveness 10% / work 90%), first tick after bad -> ONE notify:
  {'bad': False, 'when': 1789030529, 'detail': 'liveness 10.0% vs work 90.0% of the last 24h'}

forced GOOD x3 more (varying numbers, still good) -> state byte-identical across all three: True

forced BAD again (liveness 70% / work 20%) -> ONE notify, the other edge:
  {'bad': True, 'when': 1789030529, 'detail': 'liveness 70.0% vs work 20.0% of the last 24h'}

rig-notify sent.json entries touched in the preceding 2 min: 3 total
  (1 real bad-entry from the step above, + exactly 2 from this forced good/bad pair - not 5)
```

Five calls into `notify_purposes`, two of them edges, two `rig-notify` sends. Production state was then
reset back to the true measured condition (`bad: true`, real 60.0%/22.4%) so the next scheduled tick is not
misled by the synthetic numbers - confirmed quiet immediately after:

```
$ pct exec 104 -- /usr/local/bin/model-health | grep -E '\[!!\]|written'
  [!!] liveness is the largest share of the fleet's traffic ...
  written: /etc/litellm/health.json (37 routes, version 2)
rig-notify sent.json entries touched in the last 30s: []
```

### Proof: `--print` stays silent and writes nothing

```
$ md5sum notify-state.json health.json   # before
eaaa3aa9...  notify-state.json
3b312109...  health.json
$ pct exec 104 -- /usr/local/bin/model-health --print | tail -2
  [!!] liveness is the largest share of the fleet's traffic ...
  --print: nothing written
$ md5sum notify-state.json health.json   # after - identical
eaaa3aa9...  notify-state.json
3b312109...  health.json
```

### Proof: the timer still runs clean

```
$ pct exec 104 -- systemctl start model-health.service
$ pct exec 104 -- systemctl status model-health.service
     Active: inactive (dead) since Thu 2026-09-10 11:56:29 EEST; 1s ago
    Process: 34603 ExecStart=/usr/bin/python3 /usr/local/bin/model-health (code=exited, status=0/SUCCESS)
$ pct exec 104 -- systemctl list-timers model-health.timer
NEXT                         LEFT LAST                           PASSED UNIT
Thu 2026-09-10 12:06:28 EEST 9min Thu 2026-09-10 11:48:12 EEST 8min ago model-health.timer
```

`OnFailure=rig-notify@%n.service` (the crash notifier from `.guards-speak.py`'s era) is untouched, and this
run - triggered through systemd, not by hand - exited 0 and left the timer's own ten-minute schedule
undisturbed. It also stayed quiet against the (still true) bad state, confirming the systemd path and the
manual path agree.

### Where this leaves the task

Item 2 of "What remains 2026-09-10" is closed: `model-health` now has a notification path, it is
threshold-gated on the condition already measured and established earlier in this file, it has a cooldown
(its own edge-triggered state, not a bare reliance on `rig-notify`'s text dedup, which was measured here to
be insufficient for this particular message), and it was proven quiet on a healthy transition, loud exactly
once on a bad one, and quiet again across repeats of the same state - in both the real fleet and a forced
test of the deployed code.

**Item 1 (the panel's `dash_routes()` not rendering the `purposes` block) is still open** and was not
touched here - it belongs to another agent, on the panel host, per this file's own boundary
(`rig-panel-07-settings-surface`). Because one of the two remainder items is still open, this file **stays
in `docs/TASKS/`, not moved to `done/`.**


### Item 1 closed: the panel renders the split

`dash_routes()` (`devtools-stacks/host-scripts/review-server`) now passes `raw.get("purposes") or {}`
through from `health.json`, and `drawRoutes()` in the same file's inline script renders it as a new line
next to the existing client-fault breakdown. Verified live, tonight, not from the building agent's report:

```
GET /api/dash/routes  keys: [age_minutes, answering_all, client_faults, purposes, resting, rows,
                              version, windows, written]
purposes.by_purpose: work 548 rows (22.4%), liveness ..., bench 431 rows (17.6%)
```

`write_refused()` unaffected (`POST` with no token still 403); journal clean for 15 minutes after the
restart; md5 parity across the gateway, the MEGA mirror and the WSL copy (`ef70813a…`, all three).

Both remainder items are now closed. Acceptance line fully met - the split is printable **and** seen.
Moving to `docs/TASKS/done/`.
