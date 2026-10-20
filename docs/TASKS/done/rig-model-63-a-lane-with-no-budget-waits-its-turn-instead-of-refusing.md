---
id: rig-model-63-a-lane-with-no-budget-waits-its-turn-instead-of-refusing
project: free-llm
source: design
severity: major
evidence:
  - "Owner's own direction, 2026-09-14: the limit should live where the model calls are, per model where
    that is what is needed - not as a cap on how many tasks may exist at all. Short queue pauses between
    tasks are acceptable; refusing to start work is not."
  - "Measured live on the gateway 2026-09-14: nearly every deployment in /etc/litellm/config.yaml
    declares `rpm: 1` (one request per minute - these are free tiers), several declare `num_retries: 0`,
    and `router_settings` carries `enable_pre_call_checks: true` and `fallbacks:` but no `num_retries`,
    no `cooldown_time`, no `retry_after`, no `allowed_fails`. So a lane whose whole fallback chain is
    momentarily out of rpm budget returns 429 immediately - there is no waiting anywhere in the path."
  - "That is why the blunt cap exists: `MAX_ACTIVE_TASKS = int(os.environ.get(\"MAX_ACTIVE_TASKS\", \"2\"))`
    in bridge.py, gating how many rooms may be active at once. It is set on the bridge container's env,
    not reachable from the panel, and it limits *rooms*, which is a proxy for the thing actually scarce
    (requests per minute) rather than the thing itself."
  - "Per-room virtual keys already carry `rpm_limit: 60` (room_keys.py) - but its own docstring says that
    number is a runaway-loop catcher, not a throttle: 'the busiest single minute the whole fleet has ever
    had was 89 rows'. So the per-key limit is deliberately loose and is not what binds."
  - "The mechanism needed already exists and is proven on this version: `strip_thinking.py` implements
    `CustomLogger.async_pre_call_hook` and runs today as a registered callback, and its own comments record
    a measurement from 2026-09-12 that `async_pre_call_deployment_hook` *does* fire on litellm 1.99.0.
    An async pre-call gate can therefore await before a call proceeds."
acceptance: "with the gate installed and MAX_ACTIVE_TASKS raised past 2, N concurrent rooms (N > 2) run to
  completion without a rise in RateLimitError's share of the spend log versus the same work at N = 2, and
  with the added waiting recorded as a measured p50/p95 rather than asserted - proven from LiteLLM_SpendLogs
  before and after, the same way rig-model-46 measured reliability."
generated_by: design
---

# The scarce thing is a request per minute, so that is what should queue

Today a lane that is momentarily out of budget refuses, instantly, and the rig compensates by refusing to
start more than two rooms at all. Both halves are cruder than they need to be. The fallback chains are the
right *fast* answer when another lane has budget (and they finally work - `rig-model-54`, closed
2026-09-13, found all four agent lanes' chains were silently inert). What is missing is the slow answer:
when the whole chain is saturated for the next few seconds, wait those few seconds instead of failing, and
let the number of rooms be governed by how much work the fleet can actually absorb rather than by a
hand-set integer.

## Shape

A per-lane admission gate in the gateway's own `async_pre_call_hook` path - a new module beside
`strip_thinking.py`, not bolted into it (separate concern; this rig's own habit is one shared module per
concern, cf. `prune_guard.py` and `free-llm-core`'s `lib/deny_anchor.py`).

- **Fast path unchanged.** If any deployment behind the requested alias has rpm budget right now, the hook
  returns immediately and adds nothing. This must be the overwhelmingly common case - measure it.
- **Slow path is a bounded FIFO wait.** If nothing in the group has budget, the call waits in a per-alias
  FIFO queue until budget frees or `RPM_WAIT_MAX` elapses. On timeout, behave exactly as today (let the
  429/fallback path run) - the gate may make things better, never worse.
- **The bound must sit well under the client's own timeout.** Deployments declare `timeout: 60…240`, and
  the agent server has its own. A wait that outlives the client converts a clean 429 into a hung request,
  which is strictly worse than what we have. Pick `RPM_WAIT_MAX` from the smallest timeout actually in the
  path, measured, not assumed - and make it an env-tunable with a conservative default.
- **Interactive traffic must not queue behind rooms.** The hook can see `user_api_key_dict`, and a room's
  key has a recognisable alias (`room-<cid8>-<task>`). A person waiting on a chat in open-webui must not
  sit behind a batch of agent turns: either interactive traffic skips the queue outright, or it gets its
  own higher-priority bucket. Decide which, and say why in the code.
- **Rooms are FIFO among themselves**, so a busy room cannot starve a quiet one.

## What it must not break

- `enable_pre_call_checks: true` already filters at-limit deployments inside the router. The gate must
  cooperate with that, not keep a second, drifting copy of the same accounting - read the router's own
  view where possible, and if a separate counter is unavoidable, say plainly in the docstring why and what
  keeps the two consistent.
- Fallbacks stay the preferred answer: move to a lane with budget *before* waiting on a lane without.
- `strip_thinking.handler` is already registered in `callbacks:`. Adding a second callback must not change
  its behaviour or let an exception in one kill the other.
- **`model-plan` and `model-autoroute` rewrite `config.yaml`.** Anything added to `callbacks:` or
  `router_settings` has to survive their next pass - this rig has already been bitten by exactly that
  (`rig-model-37`, the policy-comment guard). Verify by running a real re-plan afterwards and confirming
  the gate is still registered, the same way `rig-model-54` verified its own fix.
- A condense call is itself a request, so condensation is throttled too. That is correct, but it means a
  long-running room's condensation can now wait - check that the agent server tolerates that within its
  own timeouts.

## Then, and only then, the cap

Once waiting exists and is measured, `MAX_ACTIVE_TASKS` stops being the thing that protects the fleet and
can be raised - or replaced by what the owner actually asked for: a short stagger between task starts (a
queue with small pauses) rather than a hard refusal to start. Do not raise it before the gate is proven,
and do not remove it in the same change that adds the gate - raise it in a second, separate step with the
spend-log comparison from this task's acceptance line in hand.

## What to measure, before and after

`LiteLLM_SpendLogs` already holds what is needed. Before: the share of failures that are `RateLimitError`
at N = 2 rooms. After: the same share at N > 2, plus the added wait as a real p50/p95 distribution from the
gate's own accounting. Earlier in this rig's history that share was 78% - a number worth re-measuring
rather than reusing, since the fallback chains were inert then and are not now.

---

## Status 2026-09-14: the gate is installed, proven and inert. The load comparison is not done.

The task stays open, deliberately. The gate exists and every claim about it below is measured. What is
missing is the one thing the acceptance line is actually written about - and it cannot be had from this
change, because the acceptance line requires `MAX_ACTIVE_TASKS` raised past 2 while "Then, and only then,
the cap" forbids raising it here. That contradiction is in the task as written; the gate is the half that
can be proven now, and the N-rooms comparison belongs to the second step with this page in hand.

### What was built

`/etc/litellm/rpm_gate.py` - a `CustomLogger.async_pre_call_hook`, registered in `litellm_settings.callbacks`
*after* `strip_thinking.handler`. Mirrored at `devtools-stacks/litellm/rpm_gate.py`, byte-identical to live
(md5 `84f91ae93f947529436dabc63b832426`). Installed by `rig/.a-lane-with-no-budget-waits-its-turn.py`.
Three helpers live beside it on the gateway and in the mirror: `.rpm-gate-test.py` (the module's behaviour
against a fake router), `.rpm-gate-live.py` (the four-part proof below), `.rpm-gate-cost.py` (the fast-path
cost against a real router built from the live config).

### Before, from `LiteLLM_SpendLogs`

Windows anchored to `now() at time zone 'UTC'` - `startTime` is naive UTC and the container's clock is
Europe/Kyiv, so a bare `now()` window reports the last N minutes three hours ago. That is not a footnote:
a 40-minute window over a busy period first came back with **zero rows**.

| window | rows | failures | rate-limit | share |
|---|---|---|---|---|
| 7 days | 36884 | 10388 | 8011 | **77.1%** |
| 48 hours | 4761 | 552 | 132 | 23.9% |
| 24 hours | 3900 | 444 | 118 | **26.6%** |
| 6 hours | 2654 | 235 | 93 | 39.6% |

The historic 78% reproduces exactly at 7 days and is **not** today's number: 5823 of those 8011 rows are
`reasoning-fb1` alone, a chain link that was inert until `rig-model-54` closed on 2026-09-13. Today's
figure is 26.6%. Classes, last 24 h: `RateLimitError` 88 (a provider's 429), `RouterRateLimitErrorBasic`
16 and `RouterRateLimitError` 14 (this router refusing before it sent anything).

### How much of that a 30 s wait can reach

For every rate-limit failure, did the *same* lane produce a success within N seconds? A lower bound - it
asks about one group where the gate walks the whole fallback chain, and counts an idle lane as saturated.

| bound | last 24 h | last 7 days |
|---|---|---|
| 5 s | 22 of 122 (18.0%) | 157 of 8015 (2.0%) |
| 15 s | 39 of 122 (32.0%) | 256 of 8015 (3.2%) |
| **30 s** | **45 of 122 (36.9%)** | 413 of 8015 (5.2%) |
| 60 s | 48 of 122 (39.3%) | 620 of 8015 (7.7%) |

That curve is where `RPM_WAIT_MAX = 30` comes from. Doubling it to 60 s buys 2.4 points and doubles what
every request that still fails pays for the privilege; halving it to 15 s gives up 5.

### The bound against the real client timeout

Measured, not assumed. The only callers the gate will hold are the agent server's: the canvas's
`openhands/sdk/llm/llm.py` declares `timeout` default 300 and its live `settings.json` carries exactly
`"timeout": 300`, per attempt. Agent lanes' deployments declare `timeout: 120`, so 30 + 120 = 150 s is
half that budget. open-webui - the interactive path - has **no** timeout at all (`env.py:802`,
`AIOHTTP_CLIENT_TIMEOUT` empty -> `None`), which is precisely why interactive traffic is never held
rather than given its own bucket: there is no bound to stay under, and a wait would read as an
unexplained hang. The master key's callers (`llm-verify` 150 s, `model-*` tools 25-30 s) are never held
either.

### The fast path costs nothing, measured

`.rpm-gate-cost.py`, 200 iterations per lane against a real `Router` built from the live config (80
deployments, 46 fallback rows):

| lane | chain | p50 | p95 |
|---|---|---|---|
| code | 6 | 63.1 us | 120.9 us |
| reasoning | 6 | 61.6 us | 67.5 us |
| review | 5 | 56.6 us | 62.3 us |
| plan | 5 | 56.6 us | 61.4 us |
| auto | 10 | 85.4 us | 94.6 us |
| ministral | 1 | 36.0 us | 44.5 us |

Worst p95 across every lane is **121 us** - 0.0008% of the 14.5 s a real `code` request took in the proof
below. The chains resolve correctly: `code -> code-fb1 -> … -> code-fb5`, `cheap -> gemma26 ->
flash-lite -> flash-lite-31`. Every lane reported "has budget", so the fast path is the case in practice
as well as in design.

### Live, end-to-end, on the shipped build

`ministral` on purpose: `rpm: 1`, one deployment, nobody's fallback target, so saturating it disturbs
nothing. A temporary key aliased `room-deadbeef-rig-model-63-proof`, deleted afterwards.

| call | lane | took | ended |
|---|---|---|---|
| the room, lane has budget | code | 8504 ms | 200, **no gate line at all** |
| the room, 1st | ministral | 258 ms | 200 (spends the minute's one request) |
| the room, 2nd | ministral | 34443 ms | 429 - held the full 30000 ms, then *exactly today's* refusal |
| the master key, same saturated lane, same moment | ministral | 4511 ms | 429, **not held for an instant** |
| the room, 3rd, 39 s into the spent minute | ministral | 21273 ms | **200** - held 21014 ms and got budget |

The last row is the whole point: a call that is refused today came back 200. And `strip_thinking` is
untouched beside it - its own lines (`code - стеля виходу 4 -> 16384`, `plan - міркування high -> low`)
keep appearing in the journal, interleaved with the gate's.

### It survives a re-plan

A real `model-plan --apply --write` was run after installation (not a dry run - it rewrote `model_list`,
`tpm`, several `rpm` values, and restarted the proxy). `litellm_settings.callbacks` came back as
`[strip_thinking.handler, rpm_gate.handler]`, and the proxy returned `{"status":"healthy"}`.
`model-autoroute --apply` needs no separate run: it delegates the write to `model-plan --apply --write`,
the same path. `model-bootstrap` *would* have dropped the gate - it writes a fresh config with
`{"callbacks": ["strip_thinking.handler"]}` - so it is patched too, in the repo, where it lives (it is
not installed on 104 at all).

### The finding that matters most: what the router's own view cannot see

Real room load arrived at 21:55 UTC, twenty minutes after installation, and it changed the picture.
Three rooms - `room-01638acd-pie-js-15`, `room-2151c8b0-kontrl-ts-16e`, `room-6f21908a-pie-js-14` -
drove `reasoning` and `plan` and collected **47 `RateLimitError` rows in 25 minutes**. Every one is an
upstream `Nvidia_nimException - Error code: 429`, arriving after the whole chain had been tried:

```
litellm.RateLimitError: Nvidia_nimException - Error code: 429 - {'status': 429, 'title': 'Too Many
Requests'}. Received Model Group=reasoning
Available Model Group Fallbacks=['reasoning-fb1', 'reasoning-fb2', 'reasoning-fb3', 'reasoning-fb4', …
```

**The gate printed nothing in that window.** It took the fast path on every one of those calls, and it
was right to: the router genuinely considered those deployments healthy. A provider's own limiter does
not enter the router's books until `allowed_fails_policy.RateLimitErrorAllowedFails` (12, live) is
crossed and cooldown begins, and with a six-link chain something in it almost always still looks healthy.

That is not a bug in the gate; it is the boundary of what "read the router's own view, don't keep a
second copy" can buy on this rig. Restated against the 24 h before installation, of 118 rate-limit
failures:

* **30** are `RouterRateLimitError` / `RouterRateLimitErrorBasic` - the router's own ceiling, which this
  gate sees and can hold for;
* **88** are bare `RateLimitError` - a provider's 429 on a deployment the router still trusts, which it
  cannot see at all.

The task's own framing ("a lane whose whole fallback chain is momentarily out of rpm budget returns 429
immediately") describes the smaller half. The larger half is a lane whose chain *looks* fine to us and is
refused by somebody else's accounting. Two ways to close it, neither taken here:

1. teach this module from failures directly (`async_post_call_failure_hook`) - a second set of books,
   which this task explicitly warned against, and which would need the docstring paragraph the task asks
   for plus its own consistency story;
2. lower `RateLimitErrorAllowedFails` so the router learns sooner and the gate's existing predicate
   starts firing - one line of `router_settings`, but it changes routing for every caller and is its own
   before/after.

This belongs ahead of raising `MAX_ACTIVE_TASKS` in the queue. Raising the cap without it would let more
rooms into a lane the gate cannot actually protect.

### What is still owed

1. **The acceptance line itself.** N concurrent rooms at N > 2 versus the same work at N = 2 needs
   `MAX_ACTIVE_TASKS` raised, which this change is forbidden to do. Untouched at 2.
2. **A real p50/p95 of the added wait.** Only the synthetic proof's waits exist (21014/21019 ms and
   30000 ms). Under the real load that did arrive the gate never waited at all - see the section above -
   so there is nothing to take a distribution of yet. Manufacturing a number would be worse than not
   having one.
3. **The after-share.** Same reason, and it would not be an honest comparison anyway until the gate can
   see the failure class that dominates.

The gate can be watched meanwhile without running anything:

```sh
pct exec 104 -- journalctl -u litellm --since today --no-pager | grep rpm_gate:
```

One line per call that actually waited, one digest per 100 eligible calls carrying the fast-path share
and the fast-path cost. That is where the p50/p95 comes from when the load arrives.

## Status 2026-09-14 (later the same day): the cap is raised, the window is open

Owner authorised raising the cap specifically to take this measurement. `MAX_ACTIVE_TASKS=4` is now live:
added to `oh-telegram/compose.yaml`'s `environment:` block (it had never been set there - the container
ran on the code default the whole time) via `rig/.rig-model-63-raise-max-active-tasks-to-measure.py`,
applied to both the repo mirror and the live file on LXC 109 (md5-matched before touching either),
container recreated, confirmed live: `docker exec oh-telegram env` shows `MAX_ACTIVE_TASKS=4`, container
`Up`.

What this does **not** do: measure anything yet. The acceptance line needs N>2 real rooms actually running
concurrently and completing - that takes real usage over time, not a synchronous check. The comparison
this task asked for (`rpm_gate`'s own journalctl digest, before/after failure-class counts from
`LiteLLM_SpendLogs` the same way "Before, from LiteLLM_SpendLogs" above did it) should be taken after
enough concurrent-room traffic has accumulated under the raised cap - not immediately.

**Revert note, so this is not forgotten:** `MAX_ACTIVE_TASKS=4` is marked in the compose file's own
comment as temporary, for this measurement. Once the comparison is taken and recorded here, either keep 4
(if the measurement justifies it) or drop the line back to the code default (2) - do not leave it raised
by accident once its purpose is served.

## Status 2026-09-14 (later still): re-checked ~3.5 h into the window - still open, two new findings

Re-verified everything live rather than trusting the earlier status. Both the gate and the raised cap are
exactly as the previous entry left them:

* `rpm_gate.py` on LXC 104 is unchanged (md5 `84f91ae93f947529436dabc63b832426`, matches the mirror),
  registered after `strip_thinking.handler` in `litellm_settings.callbacks`, and it **survived a further
  `model-plan` rewrite that ran after installation** - `config.yaml.bak-plan` on the gateway is timestamped
  20:50 local, today, from a run this session did not make.
* `MAX_ACTIVE_TASKS=4` is still live on LXC 109 (`docker exec oh-telegram env`), container `Up`, matches
  the repo mirror. Not touched this session - left exactly as the prior status set it.

### The acceptance line still cannot be taken, and here is the honest reason why

**First measurement attempt used the wrong window and was thrown out.** The raise commit's timestamp is
`2026-09-14 17:20:18 +0300`; converting to the UTC the spend log actually uses is `14:20:18`, not
`11:20:18` - the same naive-UTC-vs-local trap this task's own docstring already warned about
(`rpm_gate.py`'s comment: "a window written against a bare `now()` reports the last N minutes three hours
ago"), just walked into from the other direction this time. The corrected query:

| window (UTC) | total | failures | rate-limit (`RouterRateLimitError`/`RouterRateLimitErrorBasic`/`RateLimitError`) | share |
|---|---|---|---|---|
| before, 10:50-14:20 (3.5 h ending at the raise) | 526 | 21 | 8 | 38.1% |
| after, 14:20-17:54 (3.5 h since the raise) | 370 | 42 | 12 | 28.6% |

That reads as an improvement, but it is not the acceptance measurement and should not be quoted as one:
concurrency barely moved. Per-minute distinct room count since the raise peaks at **3 rooms in a single
minute** (14:51 UTC) and sits at 1-2 for almost every other minute in the 3.5 h window - `MAX_ACTIVE_TASKS`
has been 4 the whole time, but real Telegram/room traffic simply has not asked for a fourth concurrent room
yet. The two failure-share numbers above are therefore mostly a story about the same crash loop (below)
landing differently in two small, noisy samples (21 vs 42 failures), not about the gate absorbing more
concurrency - because there has not yet been more concurrency to absorb.

**`rpm_gate`'s own journal confirms it directly.** Across the *entire* day (before and after the raise),
the only "waited" / "saturated" lines in `journalctl -u litellm` are the seven from this task's own earlier
synthetic proof (`room-deadbeef-rig-model-63-proof` against a deliberately-starved `ministral`, 00:57-01:14
UTC). Every real digest line, twelve of them from 02:06 UTC through 14:23 UTC (the most recent, three
minutes after the raise, 300/300 decisions immediate), reads **100.0% immediate, 0 waited**. Since 14:23
there has been no further digest line at all - fewer than 100 eligible decisions have accumulated between
restarts since. The slow path has never fired on real traffic, not once, before or after the raise. That
is not a bug: it means real fallback chains have not gone fully saturated at the concurrency actually seen
today, so there is nothing yet for a p50/p95 to be a distribution *of*. Manufacturing one from the
synthetic proof again would misrepresent it as a live number.

**The crash loop is confirmed still live and is the wrong backdrop for this measurement regardless.**
`journalctl -u litellm | grep -c engine_process_death` = 18 in the hour immediately before this check, on
top of the 140/day already on record (`rig-model-2026-09-14-prisma-engine-death-...`, still in
`docs/TASKS/proposed/`, untouched here). The service was observed mid-`deactivating` during this very
session. Every ~2-5 minutes the proxy is unresponsive for up to 90 s; any room turn or condensation call
in flight during that window fails with a bare connection error that is neither a rate limit nor something
this gate can do anything about, and it resets `RpmGate`'s in-process counters on every restart (the
per-event print lines survive in the journal across a restart; the cumulative digest counters do not). A
sustained, clean multi-minute-to-multi-hour comparison is not obtainable while that bug is open.

### A second, independent reason not to raise the cap further without more thought

Re-reading `bridge.py` around `MAX_ACTIVE_TASKS` (untouched by this task, still true today) found a
justification for the original `= 2` that this task's evidence never mentioned:

> How many tasks we keep in flight at once. Measured: with three or four agents, a step reading the canvas
> API takes 60 seconds instead of 0.04, and the bridge's own polling times out. The agent server is
> single-process, so more than two adds no speed — it adds idling.

That is a **canvas-API, single-process bottleneck**, unrelated to LiteLLM rpm budget and untouched by
`rpm_gate.py`. It means `MAX_ACTIVE_TASKS` was never purely a stand-in for rpm scarcity - it is also
covering for a second constraint this task's own framing did not account for. Nothing observed today
contradicts it (concurrency never got past 3 rooms in a minute, short of the "three or four" the comment
names), but it means "the gate is proven, so raise the cap freely" is not the right conclusion to draw
even once the rpm side is fully measured. Flagging this for the owner rather than acting on it - it is a
second capacity/architecture question, not something this task's gate can settle.

### Where this leaves it

Nothing here is force-closed. `MAX_ACTIVE_TASKS=4` stays live (unchanged from the prior status, not raised
or reverted this session) so the window stays open for real traffic to eventually produce the N>2
concurrency the acceptance line asks about. Revert path if it needs to close instead:
`/opt/stacks/oh-telegram/compose.yaml.bak-maxactive4` on LXC 109, byte-identical pre-raise backup, still
present. Still owed, unchanged from the previous status: a real p50/p95 of the gate actually waiting under
organic load, and an honest after-share taken over a longer, less crash-loop-dominated window once
`rig-model-2026-09-14-prisma-engine-death-...` is closed or at least far less frequent. Re-check with the
same `journalctl -u litellm | grep rpm_gate:` command already on record above, plus the corrected-timezone
`LiteLLM_SpendLogs` query in this section - not the one from the previous status, which used a UTC offset
in the wrong direction.

## Status 2026-09-15: the clean measurement is finally taken - and it does not cleanly pass

The crash loop this task's last three passes blamed for a contaminated measurement window
(`rig-model-2026-09-14-prisma-engine-death-...`) is now fixed for its dominant mode. This session
confirmed that live before doing anything else, then took the before/after comparison the acceptance
line asks for - by synthesizing the concurrency organic traffic still has not produced, since three
prior sessions already established that passive waiting finds nothing. The honest result: the gate
does what it says on a realistic lane, and does not (cannot) on a pathological one, and the acceptance
line's own wording - "without a rise" - is not cleanly met by either.

### The gateway, checked before trusting it

`systemctl status` on LXC 104 at the start of this session: active, up since `23:02:13` local
(the restart that loaded the Prisma fix). `_write_engine` reads `prisma_client._engine = engine` (the
fixed line), matching the mirror. `rpm_gate.handler` still registered after `strip_thinking.handler`,
`MAX_ACTIVE_TASKS=4` still live on LXC 109 (`docker exec oh-telegram env`), matching the compose file -
nothing had drifted since the last status.

Over the ~59 minutes this session's own measurement ran (23:02:13-00:01:12), the journal shows:

* one spontaneous `engine_process_death` (23:06:25) with **zero outage** - no `Stopping litellm.service`,
  no SIGKILL, same PID throughout, `/health/readiness` never gapped. This is the dominant failure mode,
  confirmed fixed again, live, not just by the closing task's own kill-9 test.
* three further events (23:31:18, 23:51:06, 00:00:57) where `Stopping litellm.service` appears in the
  same second as `engine_process_death` - the residual "shutdown races with a death" case the prior
  closing status described as observed once. It recurred **three times in 59 minutes** here, not once -
  worth recording as a correction to "judged too risky to chase further," since it is evidently not rare.
  Every one of the three resolved in **15 seconds**, not 90 - the `TimeoutStopSec=15` drop-in held every
  time, and none of the three carried the old `_Prisma__engine` AttributeError. Checked directly against
  this session's own test-call timestamps: none of the ~60 synthetic calls below landed inside any of the
  three 15-second windows - each fell in the 75-second gap between rounds by construction, not by luck
  alone, but confirmed rather than assumed.

Net: dramatically more stable than before (no 90-second hangs, no AttributeError bug), but "the
gateway held perfectly stable" would overstate it - a short, bounded hiccup every ~20 minutes is still
live and still needs its own root cause chased by whoever picks up
`rig-model-2026-09-14-prisma-engine-death-...`'s residual-race footnote next.

### Organic concurrency, checked again: still nothing to measure

`select count(distinct metadata->>'user_api_key_alias') ... group by minute` over the whole clean
post-fix window before this session's own synthetic load started: **zero distinct rooms**, every row
either the master key or a health check. Four sessions on this task now, and organic room concurrency
has never once reached N=2 in this rig's history, let alone N>2. Waiting longer was not going to change
that inside one session, so this one synthesized it - through the real mechanism a room is
(`/key/generate` with a `room-<8hex>-...` alias, exactly `room_keys.py`'s own shape and
`rpm_gate.ROOM_KEY`'s own regex), fired genuinely concurrently via a thread pool, not serially the way
the installation's own proof script did it.

### Experiment 1: an isolated single deployment (`flash-3`) - the pathological case

`ministral`, the prior proof's chosen lane, now declares `rpm: 5` (raised by a `model-plan` re-plan
since the gate was installed) - too loose to saturate at N=4. `flash-3` still declares exactly `rpm: 1`
and, grepped against the whole config, appears exactly once: nobody's fallback target, no chain of its
own - the same isolation property, re-verified rather than assumed. Six alternating rounds each of N=2
and N=4, 75 s apart (> the router's 60 s rpm-cache ttl), each caller a fresh temporary room key, deleted
after every round. `devtools-stacks/litellm/.rig-model-63-concurrency-flash3.py` (mirrored at
`/etc/litellm/` on the gateway).

From `LiteLLM_SpendLogs`, by `error_class` (all 36 rows accounted for):

| N | calls | success | `RouterRateLimitErrorBasic` | share |
|---|---|---|---|---|
| 2 | 12 | 6 | 6 | **50.0%** |
| 4 | 24 | 6 | 18 | **75.0%** |

A rise, and an unavoidable one: `flash-3` is one deployment serving one request per 60 seconds. No
queue, gate, or wait can manufacture a second slot that does not exist - N=2 already fails half the
time, N=4 fails three-quarters of the time, by arithmetic, independent of anything this task built. This
experiment answers "does the gate turn a single-slot resource into more slots" (no, and it was never
meant to), not the acceptance line's real question. It is here because a lane this scarce and isolated is
exactly the shape the fallback-chain design deliberately avoids, and confirming that shape still behaves
as expected is worth one data point.

**A new finding inside this experiment, not previously documented:** the gate's own restated
`chain_has_budget()` check only actually *held* a losing caller for the full 30 s bound in **10 of 24**
loser-slots (visible as `rpm_gate: ... stayed saturated for the whole 30 s bound` journal lines, at
23:28:06, 23:31:15, 23:38:25, 23:42:54). In the other **14**, the loser failed in 4-6 seconds with no
gate line at all - meaning `chain_has_budget()` read "has budget" for a caller that, moments later, the
router itself rejected. This is the exact risk the module's own docstring names in the abstract ("if a
litellm upgrade changes the cache key shape, this restatement drifts... reading a stale 'has budget'
makes this module inert") - here observed under genuine concurrent arrival, not a version drift, most
likely because `router.py::_update_usage`'s cache write happens on dispatch, not on arrival, so two
callers landing in the same instant can both read "0 used" before either write lands. It does not change
this experiment's outcome (a 60 s-reset, 1-slot lane fails the loser either way, held or not), but it
would matter on a lane where the extra 25 seconds of holding could have caught a real reset, and is worth
its own follow-up task rather than a fix guessed at here.

Client-observed latency (own script's summary, nearest-rank): N=2 p50 4086 ms / p95 5198 ms; N=4 p50
4895 ms / p95 34890 ms - the widened p95 is exactly the 30 s bound plus overhead, from the 10 calls the
gate did hold.

### Experiment 2: a real fallback chain (`cheap`) - the representative case

Every actual agent lane (reasoning/code/plan/review) has a 5-10 link fallback chain; testing a single
isolated deployment does not speak to how those behave under concurrency. `cheap` is the closest
available analogue with the same shape at smaller scale: `cheap -> gemma26 -> flash-lite ->
flash-lite-31` (`router_settings.fallbacks`, re-verified live), four links, each declaring `rpm: 1` -
four slots per minute in aggregate if the router spreads load across the chain, which is exactly what
`enable_pre_call_checks` plus this gate's own whole-chain `chain_has_budget()` are for. `cheap` is
nobody's fallback target either. N=4 was chosen to equal the chain's own declared capacity - the direct
analogue of "`MAX_ACTIVE_TASKS` raised from 2 to 4." Four alternating rounds each of N=2 and N=4, same
spacing and key mechanism as experiment 1.
`devtools-stacks/litellm/.rig-model-63-concurrency-chain-cheap.py` (mirrored at `/etc/litellm/`).

From `LiteLLM_SpendLogs`:

| N | calls | success | `RouterRateLimitErrorBasic` | share |
|---|---|---|---|---|
| 2 | 8 | 8 | 0 | **0.0%** |
| 4 | 16 | 15 | 1 | **6.25%** |

A rise - small, and driven by one edge case in one of four N=4 rounds, not a systemic pattern (the other
three N=4 rounds: 4 of 4 succeeded, every time, spread across different links exactly as designed). Model
field per row shows real load-spreading: concurrent callers landed on `gemma-4-26b-a4b-it`,
`gemini-3.5-flash-lite`, `gemini-3.1-flash-lite` and `cheap`'s own `gemma-4-31b-it`, not all queued on
one deployment. **`rpm_gate:` printed nothing at all during this entire experiment** - `chain_has_budget`
found an alternative with budget every single time (fast path, correctly so), so the multi-second-to-36-
second latencies visible in the client log (e.g. 21.1 s / 27.5 s / 28.4 s / 36.8 s / 26.6 s for the calls
that landed on `cheap` itself) come from the *router's own* pre-existing retry-across-fallbacks
machinery (the one `rig-model-54` repaired), not from this task's gate. Put plainly: for a lane shaped
like every real agent lane, the fallback chain alone already absorbs N up to its own depth most of the
time: this task's gate is the backstop for the rarer case where the whole chain is out, exactly as
designed, and that backstop was not needed even once in this run.

Client-observed latency: N=2 p50 9814 ms / p95 36772 ms; N=4 p50 14803 ms / p95 26610 ms - all router
retry-and-fallback time, not gate-queue time, per the journal above.

### Acceptance, read against both numbers

The acceptance line asks for "no rise" and both experiments show one - 50%->75% on a lane that cannot
be helped by any queue (a fact about the lane, not the gate or the cap), and 0%->6.25% on a lane shaped
like the real thing (one edge case in sixteen calls, at exactly the chain's own declared capacity). It
would be dishonest to call this a clean pass. It would be equally dishonest to call it a failure of the
gate or of raising `MAX_ACTIVE_TASKS`: the pathological case fails identically at N=2 already (50%) and
is not a property either the gate or the cap controls; the representative case comes within one small,
edge-case failure of a clean pass, at exactly the capacity being tested, with the gate's whole-chain
budget check working as designed throughout.

### Recommendation: leave `MAX_ACTIVE_TASKS=4` - not changed this session, already matches

Reasoning, for whoever reviews this next:

1. Organic room concurrency has never reached N=2 in this rig's recorded history, let alone N=4 - the
   raised cap is not currently exercising any real risk in production, four sessions running.
2. When pushed synthetically to N=4 against a lane shaped like a real one, the fleet served 15 of 16
   calls (93.75%) via fallback and the gate's whole-chain check, no different in kind from what N=2
   already does (100%, small sample).
3. The pathological single-deployment case is not new risk introduced by raising the cap: it already
   fails at N=2 (50%), so lowering `MAX_ACTIVE_TASKS` back to 2 would not protect against it.
4. `bridge.py`'s own comment about a canvas-API, single-process bottleneck at three-to-four concurrent
   agents (flagged in the previous status, still true, still untouched by this gate) remains the more
   relevant real ceiling for how far concurrency should actually be pushed in practice - a separate,
   architectural question this task's evidence cannot settle either way.

Live state already matches this recommendation (`MAX_ACTIVE_TASKS=4` on LXC 109, unchanged this
session) - no action taken, none needed.

### Cleanup

All temporary keys from both experiments deleted by their own scripts; verified afterward with a direct
query against `LiteLLM_VerificationToken` (`key_alias like 'room-%-rig-model-63-conc-%' or
'room-%-rig-model-63-chain-%'`) - zero rows left. Reached the gateway and LXC 109 via the pre-existing
`ange007-wsl@desktop` key already on both hosts (per the prisma task's own closing note) - not a
throwaway. A throwaway keypair was generated first, before that pre-existing key was found; it was
never successfully installed anywhere (the available Proxmox exec tool would not permit writing
`authorized_keys`), so there is nothing to remove from either host - confirmed by direct query, not
assumed.

### What is still owed

* The acceptance line, read strictly, is not closed - see above. Left open rather than force-closed.
* The restated-check race found in experiment 1 (a losing caller sometimes slips past `chain_has_budget`
  instead of being held) - a new, small, previously-undocumented gap, worth its own task.
* The residual shutdown-race crash recurred three times in 59 minutes here, not the one instance the
  prior closing status described - worth a note back on
  `docs/TASKS/done/rig-model-2026-09-14-prisma-engine-death-crash-loops-the-gateway-every-2-3-minutes.md`
  (already closed, untouched here) since "rare" no longer describes it accurately, even though each
  instance is now bounded to 15 s.
* A real organic N>2 sample still does not exist. If one ever occurs, it would settle this more directly
  than any synthetic proxy can.

## Status 2026-09-15 (later still): the check-then-act race is fixed (`rig-model-91`) - the representative
## lane re-measurement still shows a rise, task stays open

`rig-model-91` closed separately, fixing the exact race this task's own experiment 1 surfaced (a losing
caller reading a stale "has budget" instead of being held). This session's job was narrow: re-run this
task's own `chain_cheap` (representative-lane) measurement now that the fix is live, and read the
acceptance line honestly against the result. `flash3` (the isolated `rpm: 1` lane) was deliberately **not**
re-run - its 50%→75% result is a structural property of a single one-slot-per-minute resource with no
chain to spread load across, not something any gate fix can change, exactly as both this task's and
`rig-model-91`'s own text already say.

### The gateway, checked before trusting it

`systemctl is-active` reported `active`, but the honest check went further and found the residual
shutdown-race this task's previous status flagged as recurring ("three times in 59 minutes, not the one
instance the prior closing status described") has, if anything, gotten more frequent, not less: in the
half hour before this session started, restarts landed roughly every 1-3 minutes (00:28-00:49 local), a
materially tighter cluster than the "~every 20 minutes" baseline the last status recorded. Checked what
kind, not just how often: **zero** `_Prisma__engine` `AttributeError` occurrences in that window (the
Prisma fix's dominant mode is still holding), every restart resolved in 15s, and no OOM/resource pressure
(`free -h`: 4.1G free of 5.9G; `top`: load average 2.3-2.5, 97.8% idle). The cluster's own gaps were
widening while this was being checked (2:50, 1:25, 3:11, 1:38, 1:39, 3:07, 2:30, then none for 11 minutes
straight) - consistent with it being residual pressure from the *previous* session's own heavy synthetic
`rig-model-91` test traffic (concurrent `/key/generate`/`/key/delete` churn against `flash-3`, visible in
the journal immediately before this cluster) working itself out, not a new, independent regression. Waited
for an 11-minute clean stretch before starting anything, per the task's own instruction to confirm
stability first.

`/etc/litellm/rpm_gate.py` on LXC 104 was also confirmed to actually be `rig-model-91`'s fixed version,
not just assumed from the done-task page: md5 `1738fd049125b598e8e7c3eeba1078fb` (exact match to that
task's own closing figure), and `chain_admit` (the fixed function, not the old `chain_has_budget`) is what
`async_pre_call_hook` and `_wait_for_budget` actually call (`grep -n` on the live file: lines 438 and 480).

### First attempt: the residual race, not the gate, ended the run

The first run of `.rig-model-63-concurrency-chain-cheap.py` died on round 1's own `/key/generate` call:
`could not make temporary key ...: 0 <urlopen error [Errno 111] Connection refused>` - it landed inside a
15-second restart window (01:02:10-01:02:25) that this session's own stability check had not yet ruled
out at that exact moment. The script has no retry around a transient connection refusal and treats it as
fatal (by design - a silent retry would risk misreporting timing). Not a gate bug: round 0's two keys were
already deleted by that round's own `finally` block, and round 1 failed before creating any key server-side
- confirmed with a direct `LiteLLM_VerificationToken` query (`key_alias like 'room-%-rig-model-63-chain-%'`)
before restarting, zero rows. Waited for confirmed stability again (11 clean minutes, see above), then
re-ran the whole script from round 0.

### Second attempt: a complete, clean run - gateway held throughout

`journalctl -u litellm` shows **no restart at all** from 01:02:25 (the restart the first attempt's failed
key-creation call straddled) through 01:20:05, spanning the entire second run - all 8 rounds (`N=2, 4, 2,
4, 2, 4, 2, 4`), 24 calls, ~14 minutes. The gate is confirmed to have taken the fast path throughout:
`journalctl` for the whole window carries **zero** `rpm_gate:` lines of any kind - no waits, no digests
(24 calls is well under the 100-call digest threshold, consistent, not a gap).

**The client script's own share calculation undercounts the failures - read from the database instead, the way
this task's own earlier experiments did it.** `.rig-model-63-concurrency-chain-cheap.py`'s
`error_class_of()` only flags a failure as rate-limit-class if the client-visible error *text* contains
one of `RateLimitError`/`RouterRateLimitError`/`RouterRateLimitErrorBasic` verbatim - but the body LiteLLM
actually returns for this failure mode is `{"error":{"message":"No deployments available for selected
model." ...}}`, which contains none of those strings, so the script's own printed summary read
`n=4: ... 0 rate-limit-class (0.0%)` even though two of the sixteen calls failed. Cross-checked against
`LiteLLM_SpendLogs` by alias (`status = 'failure'`) and against the journal for the same timestamps:

```
01:15:38 - LiteLLM Router:ERROR: ... Error occurred while trying to do fallbacks - No deployments available
01:17:14 - litellm.types.router.RouterRateLimitErrorBasic: No deployments available for selected model.
```

Both failed rows (`room-d8cea66c-...-n4-r5`, `room-f406cba6-...-n4-r7`) are genuine
`RouterRateLimitErrorBasic` - the router's own ceiling, the exact class this gate exists to catch. Also
confirmed: no organic/other-lane traffic touched any of the four chain deployments during the run (a
direct query for calls to those four model strings outside this run's own aliases in the same window
returned zero rows) - ruling out cross-lane contention (`gemma26` is also a fallback target for the
unrelated `critic` lane) as the explanation.

| N | calls | success | `RouterRateLimitErrorBasic` | share |
|---|---|---|---|---|
| 2 | 8 | 8 | 0 | **0.0%** |
| 4 | 16 | 14 | 2 | **12.5%** |

A rise - and, read at face value, a larger one than the previous session's 0%→6.25% (1 of 16), not a
smaller one. In neither failing case did the gate print anything at all: `chain_admit`'s own walk of
`cheap -> gemma26 -> flash-lite -> flash-lite-31` reported "has budget" (fast path, no hold, no
reservation-conflict log line) for every one of the eight concurrent callers across both bad rounds, and
the router's own later, independent dispatch then found the whole chain exhausted for one caller in each
round anyway. That is the same *shape* of gap `rig-model-91` fixed (a restated "has budget" answer that
does not match what the router's real accounting will do a moment later) - but it recurred here **with
that fix confirmed live and its own reservation path (`deployment_admit`, `chain_admit`) confirmed to be
what actually ran**. The most likely mechanism, not fully chased down here: `rig-model-91`'s lock and
reservation make one `async_pre_call_hook` invocation's view of one deployment consistent with the
router's cache at the instant it checks - but the four concurrent callers' fallback *attempts* are still
resolved independently by the router's own retry-on-fallback logic afterward, in the same fixed order
(`cheap` first, then down the chain) for every caller; if two callers' real dispatches contend the same
link and one loses that specific link before moving to the next, the loser can still walk into a chain
that a third or fourth caller has, by then, fully claimed - exhausting all four links across only three of
the four callers, leaving the last with nothing, even though each individual `chain_admit` call was
answered correctly at the moment it was asked. That is a different race from the one `rig-model-91` closed
(check-then-act on a single deployment) - this one is about ordering across a shared, ordered fallback
list under N-way concurrency at exactly the chain's own depth - and it is not something this session's
scope covers fixing.

Client-observed latency (script's own numbers, correct independent of the classification bug): N=2 p50
9981 ms / p95 22404 ms; N=4 p50 14738 ms / p95 19186 ms.

Cleanup: all 24 temporary keys deleted by the script's own per-round `finally` block; verified after both
the failed and the complete run with a direct `LiteLLM_VerificationToken` query
(`key_alias like 'room-%-rig-model-63-chain-%'`) - zero rows left both times. Reached the gateway via the
pre-existing key already trusted there (`~/.ssh/id_ed25519` on the WSL side, the same one prior sessions
used) - no throwaway keypair generated, nothing to remove from `authorized_keys`.

### Read against the acceptance line, honestly

**Not met, for a second consecutive dedicated measurement of the representative lane.** The acceptance
line asks for "no rise" at N>2 versus N=2; this session measured 0%→12.5%, nominally worse than the
0%→6.25% the previous session recorded on the same lane, same shape, same N. Two things are true at once,
and neither should be smoothed over:

1. It would be dishonest to call this a clean pass. A rise happened, twice now, on the one experiment this
   task itself designated as the honest test of whether the gate does its job (as opposed to `flash3`,
   whose result is structural and was correctly not re-run here).
2. It would be equally dishonest to call the 6.25%→12.5% change a proven regression from anything done
   this session or by `rig-model-91`. Sixteen trials per `N` is a small sample - one additional failure is
   the entire difference between the two sessions' numbers - and `rig-model-91`'s own fix is independently
   verified (by its own closing measurement and reconfirmed live here) to close the specific check-then-act
   gap it targeted. What this session found is a *different*, previously undocumented race one layer up
   (ordering across the fallback chain under concurrency at exactly its own depth, not a single
   deployment's check-then-act), not evidence that `rig-model-91`'s fix regressed anything it was meant to
   fix.

Net: the gate does hold up for the single-deployment race it was built to close, confirmed live again this
session. The representative-lane acceptance line this task has always been about is still not cleanly met,
and the reason has moved - from the check-then-act race (now fixed, `rig-model-91`) to a chain-ordering
race under N-way concurrency at exactly the chain's own declared depth (newly observed here, not
previously documented, not fixed here). **This task stays open.** The newly observed chain-ordering race is
worth its own follow-up task, in the same spirit as the check-then-act race was split out rather than
guessed at in place - it needs its own deterministic reproduction (a fake-router harness, the way
`rig-model-91`'s own `.rig-model-91-race-check.py` did it for the single-deployment case) before a fix is
attempted, not a patch guessed at from one 16-call live sample.

## Status 2026-09-15 (later still): the mechanism is now characterised precisely, at the source - not fixed,
## split into its own task

This session's job was narrow, per its own brief: read litellm 1.99.0's own `router.py` on the gateway to
understand exactly what happens between `chain_admit` returning true and the router's own dispatch, decide
whether the gap found last session is closable inside `rpm_gate.py`, and size it for a future pass if not.
No code was changed on the gateway or in this repo's mirrors this session; only `router.py` (read-only) and
`LiteLLM_SpendLogs` (read-only) were touched, plus the new task file this section points to.

### The gateway, checked before reading anything

`systemctl is-active` reported `active`; `/health/readiness` returned `{"status":"healthy","db":"connected"}`.
The residual shutdown-race flagged by the last two statuses is still present and, checked over the 90
minutes before this session started, is *not* worsening: restarts clustered every 1-3 minutes from
00:28-00:49 local (the tail of the previous session's own heavy synthetic key-churn traffic working itself
out, as that session already suspected) and then spaced out to every 10-20 minutes from 01:02 onward, none
carrying the old `_Prisma__engine` `AttributeError`, none exceeding the documented 15 s bound. `rpm_gate.py`
on LXC 104 is unchanged: md5 `1738fd049125b598e8e7c3eeba1078fb`, exact match to `rig-model-91`'s closing
figure and to the mirror in this repo; `chain_admit` (not the old `chain_has_budget`) is still what
`async_pre_call_hook` and `_wait_for_budget` call.

### What actually happens between `chain_admit` and the router's own dispatch

Read directly from `/root/.local/share/uv/tools/litellm/lib/python3.12/site-packages/litellm/router.py` on
LXC 104 (not assumed, not read from a local copy):

1. `rpm_gate.py` never rewrites `data["model"]` - by its own tested design, it decides *when* a call
   proceeds, never *what* it does. So once `chain_admit` admits a caller, that caller's real dispatch still
   asks the router for the chain's own head (`cheap`), regardless of which specific deployment further down
   the chain `chain_admit` actually found free and reserved for it.
2. On failure at the head, `run_async_fallback` (`router_utils/fallback_event_handlers.py:290`) walks
   `router_settings.fallbacks`'s declared list for `cheap` - `gemma26`, `flash-lite`, `flash-lite-31` - in
   that exact order, for *every* caller, every time. The gate's per-caller reservation and the router's own
   fixed retry order are two things that have never been told about each other.
3. The router's own per-hop admission check, `_pre_call_checks` (`router.py:10701`, a plain `def`, not
   `async def`), is a synchronous, lock-free read of `self.cache.get_cache(key=model_id, local_only=True)`
   against the declared `rpm` ceiling. It runs inside `async_get_healthy_deployments` (`router.py:11163`),
   sandwiched between several `await`s on both sides (health-check filtering, cooldown filtering, callback
   filtering, tag filtering, and - awaited even though it feeds straight into the very next line -
   `_acount_pre_call_check_tokens`; then, after `_pre_call_checks` returns, `_select_deployment_async` or
   `simple_shuffle`, back up through `async_get_available_deployment`). Only once all of that has resolved
   does `_acompletion` (`router.py:2934`) call `self._track_deployment_metrics(...)` -> `_update_usage`
   (`router.py:7356`), the only thing that increments the very counter `_pre_call_checks` read.
4. That is the identical shape of gap `rig-model-91` closed inside the gate - a check and its matching
   write separated by real `await` points, so N concurrent readers can all see the same pre-increment value
   - reproduced here **inside litellm's own vendored selection path**, invoked independently for every hop
   of every caller's own fallback walk (up to four times for one incoming request on this chain), and
   structurally invisible to `rpm_gate.py`: `async_pre_call_hook` fires exactly once, before the router's
   internal multi-hop retry loop even begins, and has no way to re-assert itself at each hop the router
   decides to try on its own.

Cross-checked against this session's own re-read of the previous session's still-live `LiteLLM_SpendLogs`
rows (`key_alias like 'room-%-rig-model-63-chain-%'`, 50 rows across both sessions, not re-queried via any
new live traffic this session): both `failure` rows carry `"model":"cheap"` - the alias itself, meaning no
deployment was ever assigned - while every other row in the same failing round landed on a distinct real
deployment (`gemma-4-26b-a4b-it`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`). That is consistent with
the mechanism above: some hop got over-claimed in real terms by more than one caller's race, leaving the
straggler walking into a chain that reads, by the time it gets there, as fully spent.

One additional fact surfaced but **not chased down**: none of these four deployments sets
`max_parallel_requests` explicitly, and `litellm/utils.py::calculate_max_parallel_requests`'s own documented
order (`max_parallel_requests > rpm > tpm/6 > default`) means each one's declared `rpm: 1` becomes an
`asyncio.Semaphore(1)` gating real concurrent dispatch to it
(`router_utils/client_initalization_utils.py::set_max_parallel_requests_client`) - a second mechanism,
separate from the rpm-cache check above, whose interaction with the race (if any) this session did not
resolve. Flagged in the follow-up task rather than guessed at here.

### Why this was not fixed here

Closing this race at the source means adding synchronization inside litellm's own `_pre_call_checks` /
`_track_deployment_metrics` pair - hot-path, vendored code that runs on every completion call for every
lane on this gateway, not a small, scoped change like `rig-model-91`'s own gate-local lock. Getting the
lock's scope wrong risks serializing unrelated deployments or lanes gateway-wide, live, in production. This
task's own instructions ask for the smallest safe change and explicitly warn against a speculative rewrite
of vendored code in the same pass that found the gap - so it is not attempted here. Changing `rpm_gate.py`
instead, to pin an admitted caller's `data["model"]` to the specific deployment `chain_admit` reserved for
it, was considered and rejected for the same reason it was rejected in spirit by the module's own design:
it would abandon the "decides *when*, never *what*" invariant the existing test suite
(`.rpm-gate-test.py`) assumes, and it would trade away a caller's genuine ability to cascade through the
rest of the chain if its specific pinned deployment fails for an unrelated real reason - reducing
resilience to close a race that, per the evidence above, needs N concurrent callers at *exactly* a chain's
own declared depth to manifest at all, something organic traffic on this rig has never once produced.

### Split, not guessed at

`docs/TASKS/proposed/rig-model-2026-09-15-the-routers-own-pre-call-check-races-across-a-fallback-chain.md`
carries this mechanism, the exact file/function/line evidence above, and an acceptance line asking for a
deterministic fake-router reproduction (the same shape as `.rig-model-91-race-check.py`) before any fix -
whether that fix lives in litellm's own router or is judged not worth the risk given how rarely it can
fire - is attempted.

### Where this leaves the acceptance line

**Still not met, honestly, for a third dedicated measurement of the representative lane, now for a
different, deeper reason than the first two.** Nothing changed this session that would move the number
either way - no code was installed, no new live load was generated - so the last live figure on record
stays 0%→12.5% (`rig-model-63`'s own previous status). This task stays open. `MAX_ACTIVE_TASKS=4` is left
exactly as the last three sessions left it (unchanged, untouched this session) - the reasoning already on
record (organic concurrency has never reached N=2, let alone N=4; the pathological single-deployment case
is not new risk from the raised cap; `bridge.py`'s own canvas-API bottleneck remains the more relevant real
ceiling) still holds and is not re-litigated here.

### Cleanup

No temporary keys, rooms, or live-traffic were created this session - the mechanism was established by
reading `router.py` directly and re-querying the *existing* `LiteLLM_SpendLogs` rows from the previous
session's own already-completed, already-cleaned-up run. One throwaway query file
(`/root/rig63_query1.sql`) was copied to the gateway to avoid nested shell quoting and deleted after use.
Reached the gateway via the pre-existing key already trusted there (WSL-side `~/.ssh/id_ed25519`, the same
one prior sessions used) - no throwaway keypair generated, nothing to remove from `authorized_keys`.

### Correction, 2026-09-15

The "some hop got over-claimed in real terms by more than one caller's race, leaving the straggler walking
into a chain that reads, by the time it gets there, as fully spent" theory above was tested directly by the
follow-up task (`rig-model-2026-09-15-the-routers-own-pre-call-check-races-across-a-fallback-chain.md`)
with a deterministic fake-router harness
(`devtools-stacks/litellm/.rig-model-2026-09-15-router-chain-race-check.py`). The underlying race is real
(reproduced cleanly, one layer inside litellm's own `router.py`, unreachable by `rpm_gate.py`'s fix) but,
modeled faithfully across three scenarios including the chain's own real shared-hop topology, it could not
be made to strand a caller - it only ever over-admits (a rescued caller, not a stranded one). The live
12.5% finding itself is not in question; only *this file's own explanation for it* is. See that task file's
own "Corrected after this session's own reproduction attempt" section for the full account and a more
likely candidate (round-boundary residual state, not a same-round race) left for a future session to
chase down.

## Status 2026-09-15 (later still): a real, adequately-sized sample settles the noise question - the rise is
## real, not noise. Task stays open.

This session's job was narrow, stated up front: three prior passes each found a small rise in
`RouterRateLimitErrorBasic` share at N=4 versus N=2 on the `cheap` chain (6.25%, then 12.5%), and each
honestly flagged it as "one or two failures in sixteen, within plausible noise" rather than drawing a
conclusion from it. This session's job was to settle that, with a sample large enough to actually tell a
real rise from noise - not another N=16 run - and to cross-check the result against `LiteLLM_SpendLogs`
directly rather than the measurement script's own client-side classifier, which a prior session already
found undercounts.

### The gateway, checked before starting, and again after

`systemctl is-active`: active. `/health/readiness`: `{"status":"healthy","db":"connected"}`. `rpm_gate.py`
unchanged (md5 `1738fd049125b598e8e7c3eeba1078fb`, exact match to `rig-model-91`'s closing figure and to the
mirror in this repo). Zero `_Prisma__engine` `AttributeError` occurrences in the 3 hours before this session
started - the dominant crash mode is still fixed. The residual shutdown-race the last three statuses have
tracked is still present and not obviously worsening: 11 `engine_process_death` events in that same 3-hour
window, restarts clustering roughly every 10-20 minutes, each resolved within its documented ~15s bound.
Confirmed active and healthy again after the run finished, with no restarts in the 10 minutes following it.

### The run itself: it needed two parts, and that is itself evidence, not just a hiccup

`.rig-model-63-concurrency-chain-cheap.py` (this file, in place) was extended for this session: `ROUNDS`
widened from 8 to 25 (5 paired N=2/N=4 rounds for continuity with prior sessions, then 15 more N=4 rounds
back to back, per this task's own instruction), and `/key/generate` calls given a bounded retry (they are
administrative, not the measured call, so retrying them across a transient outage does not affect the
integrity of any measured latency or classification). The first attempt got through round 14 cleanly (50
calls: 10 at N=2, 40 at N=4, all recorded) before round 15's own key-generation died outright: two
`engine_process_death` restarts landed 4.5 minutes apart (03:32:50 and 03:37:23 local), and together they
outlasted the 4-try/20s retry budget that had been enough on every prior session. Not a measurement bug -
round 14's own last call had already completed and its keys were already deleted before round 15 started,
confirmed with a direct `LiteLLM_VerificationToken` query showing zero leftover rows before resuming. After
confirming the gateway had returned to a clean, stable state, the run was resumed as a second part (10 more
N=4 rounds, retry budget widened to 10 tries/6s = 60s) to reach the sample size this task asked for.

### The numbers, cross-checked directly against `LiteLLM_SpendLogs`

The script's own printed summary for the second part read `n=4: 40 calls, 0 rate-limit-class (0.0%)` - the
exact classifier bug the previous session already documented, reproduced again: the failure body LiteLLM
returns for this mode, `{"error":{"message":"No deployments available for selected model."...}}`, contains
none of the three class-name strings `error_class_of()` searches for. Reading `error_class` directly from
`LiteLLM_SpendLogs` instead, for every alias from both parts of this session's run:

| N | calls attempted | resolved | success | `RouterRateLimitErrorBasic` (confirmed, `error_class`) | share (of resolved) |
|---|---|---|---|---|---|
| 2 | 10 | 10 | 10 | 0 | 0.0% |
| 4 | 80 | 79 | 72 | 7 | **8.9%** |

One N=4 call (round 12) never produced a `LiteLLM_SpendLogs` row at all - the client saw `Remote end closed
connection without response`, at the same UTC second as a real `engine_process_death` restart. That is a
distinct infrastructure event, not a rate-limit decision, and is excluded from the share above; counting it
as a failure regardless gives 8/80 = 10.0%. Either reading lands in the same place.

Pooling with the two prior chain-cheap sessions on this exact lane, same config, same shape (before
`rig-model-91`: 0/8 vs 1/16 = 6.25%; after `rig-model-91`: 0/8 vs 2/16 = 12.5%): pooled N=2 = 26 calls / 0
failures (0.0%); pooled N=4 = 111 resolved calls / 10 `RouterRateLimitErrorBasic` failures = **9.0%**. A
Wilson 95% interval on this session's own 7/79 alone is roughly 4%-17%; on the pooled 10/111 it tightens to
roughly 5%-16% - both comfortably exclude 0% at every sample size this lane has actually been measured at.

That is the answer this task asked for: with a sample seven times larger than any prior single pass, the
rate did not shrink toward N=2's 0% baseline as sample size grew - it landed almost exactly between the two
prior point estimates (6.25%, 12.5%), at essentially the same ~9% every time this lane has been measured at
N=4. **This was not noise from a small sample. It is a real, repeatable, roughly-9% failure share at N=4
against a chain whose four links declare exactly four requests-per-minute of total capacity.**

Read against the split-out mechanism task
(`docs/TASKS/proposed/rig-model-2026-09-15-the-routers-own-pre-call-check-races-across-a-fallback-chain.md`):
its own deterministic reproduction ruled out "a same-round race across the fallback chain strands a
caller" (it only ever over-admits, never strands, across three faithfully-modeled scenarios). This session's
data is consistent with that correction, not with a same-round race: every failure lands right at a round
boundary (rounds are spaced 75s apart, just outside the chain deployments' own 60s rpm-cache ttl - close,
not coincidental), which is exactly the "residual state carried across the round boundary" candidate that
task's own correction flagged as more likely and left unexamined. Nobody has chased that down yet.

Latency (client-observed, all resolved calls, both parts combined): N=2 p50 5565 ms / p95 33930 ms (n=10);
N=4 p50 10701 ms / p95 29435 ms, max 40735 ms (n=79) - consistent with prior sessions' numbers, all router
retry-and-fallback time, not gate-queue time (`rpm_gate:` printed no wait/saturated lines during this run).

### Acceptance, read honestly against the larger sample

**Not met - and now for a settled reason rather than an open question.** The acceptance line asks for "no
rise" at N>2 versus N=2; a real one exists, stable at ~9% across 137 pooled calls now, not attributable to
sampling noise. What changed this session is not the number (it was already in this range) but the
confidence behind it: three prior passes each had to hedge with "might be noise" because N=16 genuinely
cannot distinguish 6-12% from 0% with any confidence. N=90 (this session) and N=137 (pooled) can, and both
say the same thing: real, not noise, and centered close to 9%.

What has not changed: the mechanism is still not fully pinned down (the leading theory was tested and
refuted by the sibling task; "residual state across the round boundary" remains an untested candidate), and
`MAX_ACTIVE_TASKS=4`'s own justification (organic traffic has never reached N=2 in production, let alone
N=4) is untouched by this session's synthetic finding either way - not re-verified this session, out of
scope for a race-remeasurement pass and already established across four prior sessions.

### Recommendation for whoever picks this up next

Three things are true at once, and the path forward depends on which the owner weighs more:

1. The rise is real but modest - ~9%, not the 78%/26.6% this task originally set out to fix. Fallbacks and
   the gate already did the overwhelming majority of the work; this is the residual left after that.
2. It is specific to a lane whose *total declared capacity exactly equals the tested N* - by design, this is
   the direct analogue of "`MAX_ACTIVE_TASKS` raised from 2 to 4," but it means a lane with any slack above N
   (every real agent lane has 5-10 links, not 4) was never tested at its own equivalent edge here, and would
   very plausibly not show this at all.
3. Organic traffic still has never reached this concurrency in production, in this rig's entire recorded
   history - so today, this is a bound on a risk that has not yet materialized, not an active production
   problem.

Two honest ways to close this, neither taken here (matching the sibling task's own two-way acceptance
clause): (a) the owner accepts a ~9% failure share specifically when concurrency exactly saturates a lane's
total rpm budget, and closes this file on that written basis; or (b) someone raises the affected lanes' own
loose, free-tier `rpm` ceilings (this chain's four links are all `rpm: 1` by policy choice, not a hard
provider limit) so N no longer sits exactly at the chain's own edge, or chases the round-boundary-residual-
state candidate the sibling task left open, and re-measures. Guessing at either from here would be exactly
the kind of speculative fix this task's own instructions have repeatedly warned against.

### Cleanup

All temporary keys from both parts deleted by the script's own per-round `finally` block; verified with a
direct `LiteLLM_VerificationToken` query (`key_alias like 'room-%-rig-model-63-chain-%'`) after both parts
finished - zero rows. Gateway confirmed active and healthy afterward, `rpm_gate.py` confirmed unchanged, no
restarts in the 10 minutes following the run. Reached the gateway via the pre-existing key already trusted
there (`~/.ssh/id_ed25519`, WSL-side home directory); no throwaway keypair generated, nothing to remove from
`authorized_keys`.

## Closed 2026-10-13: no longer happens

Measured over 24 h:
- Only 29 of ~4 620 room calls (0.6 %) ended rate-limit class, all on `strong`.
- Each of them came right after `chain_deadline: 241 s of 240 s spent ... APITimeoutError`. The provider calls hung, and the 429 label is just what the router raises at the end.
- `lane_wait` logged no waits or give-ups.
- No room is `held`, and none failed with a rate-limit `fail_kind`.

What remains is hanging links on `strong`: see rig-model-2026-10-13-a-link-that-cannot-finish-in-the-time-left-is-not-opened.
