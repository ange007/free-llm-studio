---
id: rig-overseer-18-a-daily-advisory-pass
project: free-llm
source: owner-request
severity: major
evidence:
  - "six watchdogs already run on a schedule and each answers one narrow, mechanical question - model-health (throttled/broken, 10 min), model-guard (quality floor, 45 min), model-repair (2 h), model-refusals (10 min), model-widen/model-bench-refresh (nightly). None of them reasons about the fleet as a whole"
  - "tonight's self-audit agent found things none of the six could have: a claim of '0 dangling links' that had quietly become false, two closed tasks' logs disagreeing with the live config by the next day, a stray screenshot, a notifier silent for six days because a NameError predates OnFailure coverage - all pattern-level, not threshold-level"
  - "owner, 2026-09-10: a daily pass is enough - review the day's result and draw conclusions/suggestions from it, not a continuously running process"
acceptance: "once a day, a report reaches Telegram summarising the day's rooms/tasks/spend/refusals in plain numbers, plus a qualitative section - patterns a threshold cannot see; any concrete, actionable finding becomes a draft task file under docs/TASKS/proposed/, never docs/TASKS/ directly, so nothing is picked up by any dispatch or execution mechanism until a person moves it; the pass costs one bounded request against a lane that is not agent-critical, under its own budgeted key, and touches nothing outside its own report and the proposed/ directory"
generated_by: owner-request
---

# A daily pass that reasons, where the six watchdogs only measure

The existing watchdogs are the right shape for what they do - cheap, frequent, mechanical, and each one
answers a single question a threshold can decide. What none of them can do is what tonight's self-audit did
by hand: read across a day's worth of closed tasks, room outcomes and spend, and notice that two "done"
files now disagree with the live system, or that a stray artifact was left behind, or that a pattern in the
refusals points at something no single threshold crossed. That needs an LLM actually reading the day, once,
not a counter checked every ten minutes.

## What it is not

Not a new measurement mechanism - it reads what the six watchdogs and the panel already write
(`guard.json`, `health.json`, `bench-big.json`, `LiteLLM_SpendLogs`, the panel's room/task cards,
`docs/TASKS/` and `docs/TASKS/done/`, the day's `rig-notify` firings). Not an actor - it never dispatches a
room, patches a tool, or writes into `docs/TASKS/` itself. Not continuous - once a day, one bounded request.

## Design

**Name and home**: `rig-overseer`, on LXC 109 (devtools host) - alongside `canvas-lane-follow` and
`room-outcome-audit`, which already read across the gateway and the panel and already send through the
bridge's own Telegram mechanism.

**Schedule**: once a day, one timer. Pick a fixed evening time (so the report covers the day just finished
and is ready to read the next morning) unless a clearer convention emerges from reading the existing
timers - say which and why in the execution log.

**What it reads** (all already written by something else - list the exact paths/queries used):
* `guard.json`, `health.json`, `bench-big.json` on the gateway (104);
* `LiteLLM_SpendLogs` for the last 24 h, grouped by purpose and by lane, plus refusal counts (the same
  shape `rig-model-12`'s work measured tonight);
* the panel's room/task cards (`/api/tasks`, `/api/dash/rooms`, `/api/dash/routes` on 109);
* which files moved into or out of `docs/TASKS/`/`docs/TASKS/done/` in the last 24 h;
* the day's `rig-notify` firings (systemd journal or `/var/lib/rig-notify/sent.json`).

**What it produces**:
1. A **factual digest** - plain numbers, no LLM needed for this half: rooms finished/working/merged today,
   tasks opened/closed today, spend by purpose, refusal counts, which notifiers fired. Sent to Telegram
   through the bridge's existing mechanism (the same one `canvas-lane-follow`/`room-outcome-audit` use
   tonight - read the token and chat ids from `/opt/stacks/oh-telegram/.env` and `data/state.json` at call
   time, never store or print them).
2. A **qualitative section** - one bounded LLM call, through the gateway, given the digest as context, asked
   to notice patterns the digest's numbers alone don't surface. Keep the prompt to what the digest already
   assembled; don't have the model re-derive facts it can be handed directly.
3. If the qualitative pass names something **concrete and actionable**, write it as a draft task file under
   **`docs/TASKS/proposed/`** (new directory - create it), in the same frontmatter shape as every other
   task file in this project (`id`, `project`, `source: generated_by rig-overseer`, `evidence`,
   `acceptance`), but **never** in `docs/TASKS/` itself - that is the confirmation gate the owner asked
   for. Name the draft file(s) in the Telegram digest so a person knows to look, without the file being
   live or dispatchable yet.

## Constraints

* **Its own gateway key**, scoped and budgeted - follow the `rig-room-keys` pattern from tonight
  (`rig-model-13`): a named virtual key, a real daily budget, narrowed to what it actually needs. It is not
  a management key; it only needs to make one chat completion a day.
* **One request a day**, against a lane that is not agent-critical - `smart-reserve` or `reasoning` are the
  candidates; not `code`/`plan`/`fast`, which real rooms depend on. Say which lane and why.
* **Read-only against everything except its own report and `docs/TASKS/proposed/`.** It must not patch a
  tool, touch `config.yaml`, dispatch or pause a room, or write anywhere in `docs/TASKS/` outside
  `proposed/`.
* Follow this rig's own patch discipline for the new tool and its timer: idempotent, a real proof before
  claiming it works (a forced run producing a real digest and a real Telegram message, not a dry read of
  the code), and an execution log appended to this file.

## Proof this needs

A real forced run: the factual digest's real numbers for a real day, the qualitative section's actual
output, a real Telegram message delivered (quote the delivery proof the way tonight's other Telegram work
did - a real message id, not "no error"), and - if the pass found something concrete on the day it was
tested - one real draft file under `docs/TASKS/proposed/`, checked against the frontmatter shape every
other task file in this project uses. Prove the timer's schedule doesn't collide with anything already
running at that hour (`systemctl list-timers`), and prove the new key's budget is real by showing its
`max_budget`/`rpm` in `LiteLLM_VerificationToken`.

---

## Execution log 2026-09-10

Built, installed and proven on **LXC 109** (devtools, UTC). Route used throughout:
`ssh root@192.168.1.152 "pct exec 109 -- ..."`.

Scripts (both idempotent, carried by `scp` to the hypervisor then `pct push`):

* `free-llm/rig/.rig-overseer-18.py` - the tool. `sha256 f14554fa...2cc52bcf`, identical to the installed
  `/usr/local/bin/rig-overseer` (verified by `sha256sum` on both sides).
* `free-llm/rig/.rig-overseer-18-install.py` - the installer. `ast.parse` before install, `fsync` then
  `os.replace`, `.bak-rig-overseer-18` beside anything overwritten, `daemon-reload` only when a unit
  actually changed. Re-running it prints `unchanged:` for both units.

### 1. The key: `rig-overseer` in `LiteLLM_VerificationToken`

Minted through the existing restricted `rig-room-keys` reader (`/usr/local/lib/free-llm/room_keys.py`),
which already holds `/key/generate`. Read back from the gateway's own database, read-only, no value:

```
-[ RECORD 1 ]---+-----------------------------------------
key_alias       | rig-overseer
key_name        | sk-...z0ZQ
max_budget      | 0.25
budget_duration | 24h
rpm_limit       | 4
tpm_limit       |
spend           | 0
models          | {smart-reserve}
allowed_routes  | {/chat/completions,/v1/chat/completions}
budget_reset_at | 2026-09-11 00:00:00
```

`allowed_routes` is a chat-completion route and nothing else. Proven live rather than asserted:

```
1. POST /v1/chat/completions  model=smart-reserve -> 200  {"choices":[{"message":{"content":"SCOPED"...
2. GET  /key/list      -> {"detail":"Virtual key is not allowed to call this route. Only allowed to call
                           routes: ['/chat/completions', '/v1/chat/completions']. Tried to call route:
                           /key/list"}
3. POST /key/generate  -> {"detail":"Virtual key is not allowed to call this route. Only allowed to call
                           routes: ['/chat/completions', '/v1/chat/completions']. Tried to call route:
                           /key/generate"}
4. POST /v1/chat/completions  model=code -> {"error":{"message":"key not allowed to access model. This key
                           can only access models=['smart-reserve']. Tried to access code","type":
                           "key_model_access_denied","code":"403"}}
```

(4) is the part worth keeping: the key cannot reach an agent lane even if the lane table changes under it.
That refusal is a real row in `LiteLLM_SpendLogs` - `rig-overseer | code | failure | 2026-09-10 18:15:06`.

`spend` is 0 because `smart-reserve` is `nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b`, a free-tier
deployment. The budget is a real cap on a real key, not a measured cost; the numbers behind it are
`max_budget` 0.25/24h (48x the fleet's most expensive single request ever, $0.005183, so a runaway binds
hard while one honest call never does) and `rpm_limit` 4 (the pass makes one request).

**Lane: `smart-reserve`, not `reasoning`.** `reasoning` is in `guard.json`'s `usable_lanes` and is one of the
four lanes `canvas-lane-follow` points the agent profiles at, so a room can be on it at any moment - it is
agent-critical. Nothing on this rig dispatches a room to `smart-reserve`; the only other tool that names it
is `llm-verify`. The key is additionally scoped to that one model group, so the choice is enforced and not
just documented.

### 2. Where the numbers come from, and one thing I could not read

`LiteLLM_SpendLogs` is **not** queried directly from 109, and that is deliberate. Measured:

```
$ pct exec 104 -- grep DATABASE_URL /etc/litellm/.env   ->  postgresql://USER:PASS@127.0.0.1:5432/litellm
$ pct exec 109 -- bash -c "echo > /dev/tcp/192.168.1.162/5432"  ->  Connection refused
$ pct exec 109 -- which psql                                    ->  (nothing)
$ pct exec 109 -- ssh root@192.168.1.162                        ->  Permission denied (publickey,password)
```

The database is bound to localhost on the gateway and there is no psql and no route from this host.
`model-health` already runs that exact query every ten minutes and publishes its answer as the `purposes`
block of `health.json`, which `litellm-usage-push` carries to `/mnt/mega`. So the pass reads
`health.json` - which is the design's own rule ("it reads what the six watchdogs already write") rather
than a workaround. The per-**deployment** cut, which `health.json` does not carry, comes from the gateway's
`/user/daily/activity`, read through the restricted reader whose allowed routes already include it. No new
credential was added to the host.

**The gap: the day's `rig-notify` firings are not in the digest.** `/var/lib/rig-notify/sent.json` lives on
104, which has no `/mnt/mega` mount and no ssh route from 109 (both measured above). Covering it needs
either a new cross-host credential or a change to `litellm-usage-push` - patching another tool, which this
task was told not to do. The digest reports the notifiers **this** host owns and then says out loud what it
cannot see, rather than implying full coverage:

```
NOTIFIERS ON THIS HOST
  canvas-lane-follow: agent lane last moved to review
  room-outcome-audit: 1 room(s) answered once, 1 task(s) retried, 3 replaced
  note: rig-notify's own ledger lives on the gateway host and is not readable from here,
        so fleet-wide notification history is outside this digest's view.
```

Also worth knowing: `sent.json` is a hash -> timestamp dedupe ledger with no message text, so even reachable
it would answer "how many fired", not "what they said".

### 3. The forced run: real numbers for 2026-09-10

Four real runs happened. The definitive one is 18:30 UTC; the two before it are recorded in section 5
because what they exposed is the useful part.

```
free-llm daily pass - 2026-09-10 18:30 UTC (window: the last 24 h)

BLOCK A - REQUESTS BY PURPOSE: a ROLLING 24h window, grouped by PURPOSE, 1545 rows
  (source: model-health's own LiteLLM_SpendLogs query, in health.json)
  liveness    560 rows  36.2%  ok  560  failed    0  429    0         30728 tok  usd 0.000274
  bench       530 rows  34.3%  ok  488  failed   42  429    3       3313626 tok  usd 0.000818
  work        455 rows  29.4%  ok  167  failed  288  429  189      27622048 tok  usd 0.129436
  (health.json written 8m ago)

FAULTS THAT NEVER LEFT THE PROXY: 261 today, 45 in the window
  VertexAIError 429                  157
  Exception                          44
  HTTPException 401                  26
  RouterRateLimitErrorBasic          18
  ProxyModelNotFoundError 400        8
  ProxyRateLimitError 429            6

BLOCK B - TODAY BY DEPLOYMENT: the CALENDAR DAY so far (UTC), grouped by DEPLOYMENT
  276 requests (220 ok, 56 failed), 1917809 tokens, usd 0.000000
  nvidia_nim/poolside/laguna-xs-2.1                      96 req    0 failed  usd 0.000000
  mistral/codestral-2508                                 22 req    0 failed  usd 0.000000
  gemini/gemini-3.5-flash                                21 req    0 failed  usd 0.000000
  nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b           19 req    0 failed  usd 0.000000
  nvidia_nim/nvidia/nemotron-3-super-120b-a12b           19 req    0 failed  usd 0.000000
  openrouter/inclusionai/ling-3.0-flash-sante:free        7 req    0 failed  usd 0.000000
  gemini/gemini-3.5-flash-lite                            6 req    0 failed  usd 0.000000
  openrouter/inclusionai/ling-3.0-flash-fin:free          5 req    0 failed  usd 0.000000
  (+ 19 more deployments: 38 req, 13 failed - top 8 shown)
  (43 req and 43 failure(s) in the header are attributed to NO deployment: a
   request refused before a deployment was chosen has no model to charge.)

LANES (model-guard, written 37m ago)
  code       ok         1.6s  openrouter/inclusionai/ling-3.0-flash-fin:free tool call
  plan       ok         2.6s  gemini/gemini-3.1-flash-lite                   tool call
  reasoning  ok         2.9s  openrouter/inclusionai/ling-3.0-flash-sante:fr tool call
  review     ok         1.5s  openrouter/inclusionai/ling-3.0-flash-fin:free tool call
  usable: code,review,reasoning,plan | recommended: review | paused: no

ROUTES: 28 answering, 0 resting (snapshot 8.4 min old)

ROOMS: 7 on the canvas (finished 7); 1 created in the window
  bf532be6 finished  vicus-arch-46-task-edit-split                ?  1687s  refusals 0

TASK CARDS ON THE PANEL: 7 (working 7)
TASK FILES TOUCHED IN THE WINDOW: 5 open, 7 in done/
  open  rig-canvas-19-room-worktrees-are-not-worktrees                 2m ago
  open  rig-overseer-18-a-daily-advisory-pass                          25m ago
  open  rig-repo-05-core-and-canvas                                    3h 2m ago
  open  rig-model-06-tools-ok-is-measured-on-the-wrong-path            5h 2m ago
  open  rig-model-13-no-request-can-be-traced-to-a-room                5h 25m ago
  done  rig-model-17-fallbacks-list-dangles-and-duplicates             5h 53m ago
  done  rig-health-16-notify-never-fires-and-a-parse-cannot-catch-why  6h 2m ago
  done  rig-model-14-three-deployments-have-no-key                     6h 14m ago
  done  rig-model-15-three-small-gateway-findings                      8h 18m ago
  done  rig-model-12-health-checks-outnumber-the-work                  8h 51m ago
  done  rig-panel-07-settings-surface                                  9h 39m ago
  done  rig-panel-11-a-working-room-reads-as-merged                    20h 56m ago

NIGHTLY BENCH: 184 deployments, 4 measured today, 3 unrouted
```

### 4. The qualitative pass, verbatim

One request. `one call to smart-reserve in 110.8s - prompt 2271 tok, completion 5353 tok, served
smart-reserve`. Its own spend row: `rig-overseer | nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b | success |
2271 | 5353 | 2026-09-10 18:30:36`.

```
PART 1 - PATTERNS
- Work traffic fails at 63% (288/455) with 189 rate-limits, yet all four model-guard lanes report healthy
  on different deployments (OpenRouter, Gemini 3.1) - the guard watches lanes, not the work purpose.
- VertexAI 429s dominate proxy faults (157/261 today) but the two Gemini deployments on VertexAI show zero
  failures in the calendar-day view; work traffic appears to hit a different VertexAI quota pool that
  doesn't fall back to the healthy lanes.
- Only 4 of 184 deployments were measured in the nightly bench; the bench purpose still generated 530 rows,
  suggesting repeated hits on the same tiny subset.
- One room finished (vicus-arch-46-task-edit-split) with zero refusals after 28 minutes; the room-outcome
  audit still reports 3 replacements across 7 finished rooms.
- Task rig-model-13 ("no-request-can-be-traced-to-a-room") has been open 5+ hours while 43 requests today
  were refused before a deployment was chosen - the tracing gap the task addresses is live.
- The fleet is quiet on cost (usd 0.000000 across all deployments) and the notifiers' ledger is on another
  host, so fleet-wide alerting health is invisible here.
```

It then emitted two findings, both `major`, which became the two draft files below.

### 5. What the first two runs exposed (and why the digest changed)

This is the part I would want to read. The pass is only as good as the digest it is handed, and the first
two runs proved that twice.

**Run 1, 18:20 UTC** - worked end to end (5 drafts, Telegram `message_id 10465, 10466, 10467`), and **two of
its five findings were false**. It compared Block A's `work ... usd 0.129436` against Block B's
`usd 0.000000` and concluded "work traffic is not flowing through the listed gateway models". Both numbers
were right; the comparison was meaningless, because Block A is a rolling 24 h grouped by purpose and Block B
is a calendar day grouped by deployment, and my digest printed them adjacently with neither labelled. Fixed
in the digest (explicit `BLOCK A`/`BLOCK B` headers naming each window and grouping, and a line saying
`usd 0.000000` means free tier) and in the prompt (a rules block: never report a disagreement across
blocks; a `done` file is closed; a high 429 rate on `work` is this rig's normal weather on free tiers).

**Run 2, 18:23 UTC** - the corrected digest, and the call **timed out**, verbatim:

```
== the qualitative pass
  no qualitative section this pass: HTTP 0 timed out
...
  [!!] the qualitative call failed: HTTP 0 timed out
  Telegram accepted a message: message_id 10468
  Telegram accepted a message: message_id 10469
```

Two things worth noting. First, it degraded correctly: the factual digest still went out, and a failed call
did **not** consume the day's one-call budget, so the next run retried. Second, the cause: `smart-reserve`
emits `reasoning_content` that `max_tokens` does not bound (run 1 spent 2393 completion tokens, the
definitive run 5353), and `config.yaml` gives the deployment `timeout: 150` with `num_retries` behind it, so
one legitimate request can exceed a 240 s client limit. `LLM_TIMEOUT` is now 600 s, with no retry - the
design buys one request a day, so a timeout costs the day's qualitative section and nothing else.

**Run 3, 18:28 UTC** - two findings, no cross-block error. Its top finding was about my own digest: Block B's
rows summed to 193 against a header of 274, with 0 failures per row against 56 in the header. Checked
directly, it was half right:

```
header: requests 276 ok 220 failed 56
model rows: 27
sum over ALL model rows: requests 233 failed 13
```

27 deployments existed and I printed 8 - that truncation was mine, unlabelled. The remaining 43 requests and
43 failures genuinely are attributed to no deployment, because a request refused before a deployment is
chosen has no model to charge (the same faults the `client_faults` block counts). Both are now stated in the
digest, so the pass cannot spend a finding on it again. **A tool whose first act was to find a real defect
in its own input formatting is behaving as intended**, but the defect should not have been there.

`MAX_DRAFTS = 3` was added in the same pass, `major` kept first: run 1's five files were a reading list, not
a finding list.

### 6. The drafts, and the gate

Two files, both under `proposed/`, both matching the frontmatter shape:

```
/mnt/mega/free-llm/docs/TASKS/proposed/
  README.md
  rig-overseer-2026-09-10-add-work-purpose-lane-to-model-guard-so-63-failure-rate-trig.md
  rig-overseer-2026-09-10-verify-fallback-logic-covers-work-traffic-path-to-vertexai-a.md
```

```
---
id: rig-overseer-2026-09-10-add-work-purpose-lane-to-model-guard-so-63-failure-rate-trig
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "Block A: work 455 rows, ok 167, failed 288, 429 189"
  - "LANES: code/plan/reasoning/review all ok on openrouter/inclusionai and gemini/gemini-3.1-flash-lite"
  - "FAULTS: VertexAIError 429 157 today"
acceptance: "A 'work' lane appears in model-guard output with its own deployment and health status."
generated_by: rig-overseer
proposed_on: 2026-09-10
---
```

Checked against this file's own frontmatter with `yaml.safe_load`: both drafts parse, and each carries every
key the real task file has (`acceptance, evidence, generated_by, id, project, severity, source`) plus
`proposed_on`. Each draft body also carries a warning that an LLM wrote its reasoning from a digest, so
whoever promotes it checks the numbers first.

`docs/TASKS/` itself was **not** written to - it still holds only the six real task files (`rig-canvas-19`
in that listing is another agent's file from tonight, not this tool's). The gate is structural, not
remembered: `_draft_path` is the only function that produces a path to write, and every attempt to leave
`proposed/` lands back inside it -

```
PROPOSED = /mnt/mega/free-llm/docs/TASKS/proposed
ALLOWED 'ok-name.md'                          -> .../proposed/ok-name.md
ALLOWED '../rig-model-99-escaped.md'          -> .../proposed/rig-model-99-escaped.md
ALLOWED '../../../etc/passwd'                 -> .../proposed/passwd
ALLOWED '/mnt/.../TASKS/rig-model-13-....md'  -> .../proposed/rig-model-13-....md
ALLOWED '../done/rig-model-12-....md'         -> .../proposed/rig-model-12-....md
```

(`basename` does the work; the realpath check behind it is a backstop that consequently never fires.)

And nothing will pick a draft up, which is checked rather than assumed: `review-server` enumerates tasks
with a flat `os.listdir(docs/TASKS)` filtered on `name.endswith(".md")`, so the `proposed` **directory** is
skipped, and a dispatch resolves only `TASKS/<id>.md` or `TASKS/done/<id>.md`
(`review-server:1518`, `:2193`).

The directory is under the MEGA-synced tree deliberately: it is the same path the owner sees locally, so a
draft is visible without logging into 109.

### 7. Telegram

Delivered through the bridge's own mechanism - token from `/opt/stacks/oh-telegram/.env`, chat id from
`data/state.json` `bindings`, both read at call time, neither stored nor printed. Message ids from the
API response:

```
definitive run (18:30):  message_id 10473, 10474, 10475
run via systemd (18:34): message_id 10482, 10483
```

The report is split on line boundaries under Telegram's 4096-char cap. Markdown is tried first and falls
back to plain text, because part of the message is an LLM's prose and one unbalanced backtick loses the
whole message. Run 1 hit exactly that and the fallback carried it:

```
  [!!] Telegram refused (400, parse_mode=Markdown): {"ok":false,"error_code":400,"description":
       "Bad Request: can't parse entities: Can't find end of the entity starting at byte offset 1185"}
  Telegram accepted a message (plain text, Markdown was refused): message_id 10465
```

### 8. The timer

```
[Timer]
OnCalendar=*-*-* 20:40:00
AccuracySec=1min
RandomizedDelaySec=0
Persistent=true
```

```
NEXT                           LEFT LAST PASSED UNIT               ACTIVATES
Thu 2026-09-10 20:40:00 UTC 2h 6min -         - rig-overseer.timer rig-overseer.service
$ systemctl is-enabled rig-overseer.timer -> enabled
$ systemctl is-active  rig-overseer.timer -> active
```

**Why 20:40 UTC.** 109 runs UTC, 104 runs EEST (+3) - checked, because half the collision arithmetic
depends on it. 20:40 UTC is 23:40 in the owner's timezone: the day is finished and the report is waiting in
the morning, which is what the design asked for. Collisions, from `systemctl list-timers --all` on both
hosts:

* on 109 the nearest daily units are `systemd-tmpfiles-clean` at 16:02 and `dpkg-db-backup`/`state-backup`
  at 00:00/00:05 - **nothing daily between 19:08 and midnight** except this;
* on 104, 20:40 UTC = 23:40 EEST. Nearest are `model-repair` 22:44 EEST and `apt-daily` ~23:34 EEST, the
  latter on a different host talking to Debian mirrors, not the gateway;
* it is nowhere near `model-bench-refresh` (04:42 EEST = **01:42 UTC**), nor `model-widen` (00:25 UTC),
  `litellm-unpin` (01:20), `model-autoroute-check` (01:47), `model-guard-sweep` (01:55) or `rig-health`
  (03:10 UTC).

The sub-hourly units on 109 (`canvas-watch` 15 min, `canvas-lane-follow` 10 min, `container-limits`/
`goal-watch`/`site-watch` 5 min) are `OnUnitActiveSec` and therefore drift; they will sometimes co-occur
with this and it does not matter - one chat completion and a handful of local reads.

`Persistent=true` because this runs unattended for a long time and a host asleep at 20:40 should still
produce the day's report when it wakes. There is no `OnFailure=` - no unit on 109 has one; that convention
lives on 104 with `rig-notify`, which this host cannot reach (section 2).

### 9. Run it twice - it does not error, and it does not pay twice

The one-call-a-day rule is enforced in the tool, not left to the timer, so a manual run or a systemd
re-trigger cannot double the spend. Second consecutive run, default flags:

```
== the qualitative pass
  today's pass already ran (18:30 UTC) - reusing its answer rather than paying for a second call.
  (--force buys a new one)
...
== drafts
  already proposed: rig-overseer-2026-09-10-add-work-purpose-lane-to-model-guard-so-63-failure-rate-trig.md
  already proposed: rig-overseer-2026-09-10-verify-fallback-logic-covers-work-traffic-path-to-vertexai-a.md
  docs/TASKS/ itself: not written to
== the report
  reused today's qualitative answer - no second request was made
  Telegram accepted a message: message_id 10480
  Telegram accepted a message: message_id 10481
done: 0 draft(s), 2 Telegram message(s) delivered (ids: 10480, 10481)
```

Exit 0. The factual digest is recomputed (so the second report is current, not a replay), the qualitative
section is reused, no draft is duplicated, and no request is bought. Through systemd rather than by hand:

```
$ systemctl start rig-overseer.service
Result=success
ExecMainStatus=0
Finished rig-overseer.service - A daily advisory pass over what the watchdogs and the panel already wrote.
```

`--force` buys a second call and says so; `--no-llm` and `--no-send` both exit 0.

### 10. The boundary, audited rather than promised

Every write the installed tool can perform:

```
158:  os.makedirs(STATE_DIR)         162:  open(tmp,"w")  164: os.replace(tmp, STATE)      # its own state
259:  os.makedirs(STATE_DIR)         262:  open(fd,"w")   266: os.replace(tmp, KEY_FILE)   # its own key
738:  os.makedirs(PROPOSED)          788:  open(tmp,"w")  792: os.replace(tmp, path)       # via _draft_path
```

Three targets: `/var/lib/rig-overseer/` (its own state, 0700; the key 0600) and `proposed/`. No
`subprocess`, no `shutil`, no `os.remove`, no `unlink`. Nothing else on 109 was modified -
`find /usr/local/bin /usr/local/lib/free-llm -newermt "-70 minutes"` returns only `rig-overseer` and its
`.bak`. No room was dispatched, paused or resumed; no other tool was patched; `config.yaml` was not touched.

### 11. One request a day is enough - it was not close

Worth recording, since the brief asked to be told if one call could not do the job. The definitive prompt
was **2271 tokens** against a deployment with `max_tokens: 8192`, so the digest fits one context with room
to spare, and a single pass produced both the prose and the structured findings. No second call is needed
and none is made. If the digest ever outgrows one context the honest fix is to trim the digest, not to add a
second request.

### Acceptance

Met on every clause.

* **once a day, a report reaches Telegram** - `rig-overseer.timer`, 20:40 UTC, enabled and active;
  `message_id 10473/10474/10475` and, via systemd, `10482/10483`.
* **the day's rooms/tasks/spend/refusals in plain numbers** - section 3, no LLM involved in assembling any
  of it.
* **plus a qualitative section** - section 4, verbatim, one request.
* **any concrete finding becomes a draft under `docs/TASKS/proposed/`, never `docs/TASKS/`** - two drafts,
  correct frontmatter; the gate proven by traversal attempts and by reading how the panel enumerates tasks.
* **nothing picked up until a person moves it** - `os.listdir` + `.md` filter skips the directory; dispatch
  resolves only `TASKS/<id>.md` and `TASKS/done/<id>.md`.
* **one bounded request against a lane that is not agent-critical** - `smart-reserve`, enforced by the key's
  `models` scoping, once per calendar day enforced in the tool.
* **under its own budgeted key** - `max_budget` 0.25/`24h`, `rpm_limit` 4, `allowed_routes` chat-completion
  only, management routes refused live.
* **touches nothing outside its own report and `proposed/`** - section 10.

### What remains

One item, named rather than buried: **the day's `rig-notify` firings are not in the digest** (section 2).
`/var/lib/rig-notify/sent.json` is on 104, which has no shared mount and no ssh route from 109. Closing it
means either a new cross-host credential or a change to `litellm-usage-push` - both outside this task's
boundaries, and the owner's call. The digest states the gap on every run rather than implying coverage it
does not have. Everything else in the design's input list is read.
