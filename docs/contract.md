# The contract between the core and anything built on it

The core is a gateway and the tools that decide what a lane means. Everything else here - the canvas, the
panel, the Telegram bridge, the application host - is one rig's opinion about how to use it, and none of it is
required. This document is the seam: what the core promises, in what shape, and what a consumer may rely on.

Everything below is versioned by `version` in each file. A consumer must check it and refuse rather than
guess: a missing field is a bug, a bumped version is a decision.

## 0. The contract level

One number names the whole contract: **level 1**. A release (`release.toml`, `contract = 1`) carries it, and `rig-release cut` refuses a
studio release whose pinned core serves another level. A change to any row below that is not additive raises the level, and a level
change is a MAJOR release (docs/design/2026-10-25-self-update-from-release-tags.md, section 3). The table is checked by
`tests/test_contract_level_2026_10_26.py` against the code that writes and reads each file.

| level 1 | `version` | written by | read by |
|---|---|---|---|
| `usage.json` | 2 | `core/litellm/model-usage-json` (`CONTRACT_VERSION`) | `devtools-stacks/host-scripts/litellm-usage-push` (`CONTRACT_VERSION`) |
| `guard.json` | 1 | `core/litellm/model-guard` (`"version"`) | `devtools-stacks/rig-core/rigcore/audit/config.py` (`CONTRACT_VERSION`) |
| `health.json` | 2 | `core/litellm/model-health` (`VERSION`) | |
| `model-watch` report | 2 | `core/litellm/model-watch` (`REPORT_VERSION`) | `devtools-stacks/host-scripts/model-watch-notify` (`CONTRACT_VERSION`), `devtools-stacks/host-scripts/litellm-usage-push` (`REPORT_CONTRACT_VERSION`) |

The core's copy of this file said `usage.json` was version 1 while its own producer writes 2 (the rig's copy was right). The core
task `free-llm-core-2026-10-26-contract-md-carries-the-level-table` moves this table into the core's copy; once the pin carries it,
this file becomes a pointer to `core/docs/contract.md`.

Current: **version 2** for `usage.json` (2026-09-15), **version 1** for `guard.json`, **version 2** for
`health.json` (2026-09-08) and **version 2** for the `model-watch` report (2026-09-13).

## 1. The endpoints

One port answers both protocols. There is no second proxy and no protocol shim to install.

| protocol | path | auth |
|---|---|---|
| OpenAI | `POST /v1/chat/completions`, `GET /v1/models` | `Authorization: Bearer <key>` |
| Anthropic | `POST /v1/messages` | `x-api-key: <key>` (or `Authorization`) |

Measured on 2026-09-08 from a host with no core files on it: `200` on both, and `403 key not allowed to
access model` when a restricted key names a paid lane.

**Model names are lanes, not models.** `code`, `review`, `reasoning`, `plan`, `fast`, `bulk` - what serves a
lane changes whenever the measurement changes, which is the point. Two aliases exist for consumers that
cannot follow that:

* `lane` - re-pointed by `model-guard` at whatever it last measured as working, and never at a model in
  `agent_unfit`. This is the name a client should use unless it has a reason not to.
* the Anthropic tier names (`claude-opus-5`, `claude-sonnet-5`, `claude-haiku-4-5`, and the 4.5/3.5 spellings)
  map onto `reasoning`, `code` and `fast` so unmodified Anthropic clients work.

A reply may open with a `thinking` block: the free heads reason out loud, and the answer is in the `text`
block after it.

**Keys.** The master key stays on the gateway host. A consumer gets a virtual key with its own model list,
rate limit and budget (`workstation-key` issues one). A key naming a model outside its list gets `403`; over
its budget it stops. This is what makes it safe to hand the endpoint to a laptop.

## 2. `/etc/litellm/usage.json`

Written by `model-usage-json` (every 15 minutes in this rig, but the schedule is the consumer's business).
What was spent, on what, and against which ceilings.

```
version        2
written        epoch seconds
hour, day      {"rows": [...], "totals": {...}}   the spend log, grouped
  rows[]       alias, served, calls, failed, avg_s, tok_in, tok_out, spend
history[]      hour, calls, failed, tok_in        25 hours, for a chart
failures       {"hour": {...}, "day": {...}}      counts by error class *and message*
  rows[]       alias, reason, message, failures, tok_in
  reason       the exception class LiteLLM recorded - `RateLimitError`, `Exception`, …
  message      the text underneath it, which is the part that names a cause. Flattened to one
               line and redacted: `gAAA…` -> `<ciphertext>`, `sk-...XXXX` -> `<key>`, any run
               of 16+ hex characters -> `<hash>`. Up to 200 characters
limits         caps, paid, purse, rows
  rows[]       lane, kind, known, lane_on, percent, ceiling_percent, resets_at, note
  lane_on      the policy's own `paid:` switch for that lane (a lane with no entry, such as a
               free band, is `true`)
  rows[] shapes  one row per window of every basket in `quota-state.json`, whatever the provider:
               a share used -> kind `purse: <window>` (percent, ceiling_percent, resets_at, status);
               a dollar credit -> kind `balance` (value, unit `$`, spent_today, floor);
               anything counted -> kind `daily allowance` (reset within a day) or the window's
               own kind (unit, limit, used, left, resets_at, estimated); a paid lane with no
               row in the state -> kind `no reader`, known false
  purse        {window: {percent, resets_at}} of the first basket that has windows given as a
               share used - what the dispatcher reads
lanes          {basket: {lane alias: links}} (added 2026-10-05, additive, no version bump): from
               the router's config.yaml, which lanes each provider is a link of; `links` is the
               number of its deployments on that lane (`-fbN` stripped from the alias)
allowances[]   provider, policy_name, served_as, free, auto_routed, calls, failed,
               tok_in, percent, day_capacity, request_cap, rpm, source, capacity_source,
               models (added 2026-09-27)
  auto_routed  the basket is in the policy's top-level `enabled:` list - free and routed
               without being asked for. **Not** "this provider is switched on": a paid
               subscription lane is rightly absent from that list while carrying the day's
               traffic, and a consumer that reads it as on/off will say a working lane is off
  free         the basket is in the policy's `free_providers` list
  policy_name  the basket as the policy names it, or null when the policy says nothing about
               it at all (no capacity, not auto-routed, no paid entry)
  day_capacity/percent  the worst (tightest) figure among the provider's own served models -
               a model's own `model_capacity` entry where the policy has one, the provider's
               blended `capacity` otherwise. Not calls-over-blended-capacity any more (see
               `capacity_source` below)
  capacity_source  which table produced `day_capacity` - `"model_capacity: <pattern>"` or
               `"provider capacity"`
  models[]     model, calls, failed, tok_in, day_capacity, percent, capacity_source - the
               same figures per model actually served under this provider today, sorted by
               percent descending
cooldowns      the router's own cooldown list, `model-cooldowns --json` (added 2026-09-22)
  known        false when it could not be read (proxy without cooldown_bound, a restart that
               did not publish) - unknown, not "nothing cooled"; `why` says which
  checked      epoch seconds the list was read; every `back_in` / `remaining` is from here
  ceiling      the longest cooldown the proxy will hold (900 s); a provider may ask for more
  deployments[] model_name, model, api_host, remaining, until, asked, held, clamped, reason
  lanes_out    {model_group: {cooled, of, back_in, asked_max}} - every deployment cooled
  chains_out   {entry alias: {links, cooled, missing, back_in}} - head and every fallback
               cooled or missing: a call answers `No deployments available`
  clamped_recent[]  the last clamps (asked > ceiling), kept after they expire
error          "" when the read succeeded
```

**`allowances[].capacity_source` and `allowances[].models[]`, added 2026-09-27, additive and not a version
bump.** Until now a provider's `day_capacity`/`percent` came only from `capacity` - the provider-wide number
(`google: 14400`, which is Gemma's own ceiling). Every Gemini flash model behind `google` is capped at 20
requests a day (`model_capacity`), and summing them into Gemma's figure hid a real exhaustion: three rooms
on `review` died on a Google 429 the same night this read `google 3.7% of 14400`
(rig-model-2026-09-22-the-allowance-counter-cannot-see-a-real-quota-refusal). The provider row now reads
whichever of its own models is closest to its own ceiling - `model_capacity` where the policy has one for
that model, `capacity` otherwise - and `capacity_source` says which. `models[]` carries the same figures
per model, for a consumer finer-grained than one percent per provider.

**`cooldowns`, added 2026-09-22, additive and not a version bump** (the same reasoning as `failures[].message`
below). The allowances count calls and a deployment in the router's cooldown makes none, so a lane can read
96% of its day left and answer every call `No deployments available` - three rooms died that way on
2026-09-22. A consumer deciding whether to start work on a lane reads `lanes_out` for every alias the lane's
chain reaches (`rig-autodispatch`'s `cooled_out()`), and recomputes against `checked`, not `written`.

**`cache_share`, added 2026-10-18, additive and not a version bump.** How much of a room's prompt each served model answers from the
provider's prompt cache, over `window_hours` (168) of successful calls of the room lanes (`lanes`: every role whose shape is `loop`) with
more than `min_prompt_tokens` (20000) prompt tokens: `{calls, tok_in, window_hours, min_prompt_tokens, gap_minutes, lanes, models[]}` or
`{error}` when the spend log could not be read (never an empty all-clear). `models[]` (top 40 by `tok_in`) is `{model, calls, tok_in,
cached_tokens, cached_share, zero_calls, zero_share, token_share, held_share, held_calls, never_reports, causes{}, cause?}`; `model` is the
spend log's served-model string (the same string as `day.rows[].served`). `causes` is the prompt tokens of the zero-cache calls by what the
room's previous call says (`zero_gap`: first call or idle over `gap_minutes`, `zero_switch`: the previous call was another model,
`zero_miss`: the previous call on this model hit, `zero_streak`: it had none either). `cause` is present only for a model with at least 5% of
the tokens and zero-cache calls over 30%: `provider_no_cache` (the provider keeps none, or the previous call had none either), `rig_prefix`
(a model switch, a first call or a resume: the rig's) or `replica_miss`. `held_share` is the cached share of the calls the rig did not break
(`zero_gap`, `zero_switch` left out): what the route delivers when given a warm prefix, which is the figure `model-plan` breaks a tie between routes of EQUAL rating by (never above a rating, and only for a route whose price or
limit counts tokens: `cache_share.held_class`, `modelplan.evidence.cache_held_class`, `modelplan.limits.token_bound`).

**`room_switches`, added 2026-10-19, additive and not a version bump.** How often a room's next call is answered by another model than its
previous call, over `window_hours` (168), for the lanes `lanes_read` (the same loop-role lanes as `cache_share`): `{lanes{lane: row}, total: row,
rooms, window_hours, min_prompt_tokens, gap_minutes, lanes_read}` or `{error}` when the spend log could not be read (never an empty all-clear).
A row is `{calls, based, switches, switch_share, kinds{}, cache_after_switch, cache_after_same, big_calls_after_switch, big_calls_after_same}`:
`kinds` counts the successful calls by what the room's previous successful call says - `first` (none), `gap` (idle over `gap_minutes`), `same`
(the same model), `cross` (another lane: an escalation), and the three changes of model inside one lane: `failed` (a failed request of the room
lies between), `fallback` (no failure logged, answered by a `<lane>-fbN` link: the lane's group failed the request) and `lane` (no failure, the
lane's own group answered: mostly the return from a fallback to the head). `switches` is those three, `based` is switches plus `same`,
`switch_share` their ratio; `cache_after_switch` / `cache_after_same` is the cached share of the prompt tokens of the calls over
`min_prompt_tokens` that followed a switch / a call on the same model. `rooms` is `{rooms, models_median, models_p90, calls, off_dominant_calls,
off_dominant_share}` over the keys with at least 10 calls: distinct served models per room and the share of calls answered by a room's
non-dominant model, or null. The measurement of `room_sticky` (core `litellm/room_sticky.py`): the same window before and after it is live.

**`cooldowns.holds`, added 2026-10-04, additive.** What the gateway's `quota_gate` holds: `{known, why, aliases}`, where
`aliases[alias]` is one row per deployment of that alias in the router's order, `{model, provider, until, why, kind}` with
`kind` `held` (a 429 held for as long as the provider said) or `spent` (a provider out until its reset) and `until` an epoch
(0 and `kind` "" when nothing holds it). `known: false` is "the gateway has not said", never "nothing held". A consumer deciding
whether a lane can take work asks whether one link has `until` no later than a request would wait (`rig-autodispatch`'s
`lane_links_free()`); it compares `until` with its own clock, not with `written`. A declared `day_capacity` is not a lane's
verdict: it is a figure the owner wrote down, and a provider can have none.

`resets_at` is what a consumer should show instead of inventing a countdown: allowances reset on the
provider's clock, not ours.

**Version 2 (2026-09-15)** renamed two fields and nothing else. Both were called `enabled`, in one file,
answering two different questions - `limits.rows[].enabled` was the paid switch, `allowances[].enabled`
was auto-route membership. A page showing both, one card each, printed "on" and "off" for the same
working lane, and the fallback that produced it was reading the second as if it were the first
(rig-panel-81, rig-panel-83). They are now `lane_on` and `auto_routed`. Version 1's spelling is not
written any more; a consumer that must read both should translate on the way in, once, rather than
accept either name at each use - `review-server`'s `usage_forward()` is this rig's copy of that.

**`failures[].message`, added 2026-09-15, additive and deliberately not a version bump.** A class name
is not a cause. Measured on this rig at 19:13 UTC that day: 259 of the day's 462 failures sat under
`Exception` (151), `HTTPException` (61) and `KeyNotFoundError` (47), and grouping the same rows by
`error_message` attributed all 259 with no residue - one client, one route, three broken credentials.
A reader of the old shape could not get from "151 Exceptions" to that without a journal correlation and
six hand-written queries. Since this rule says a consumer must check `version` and refuse rather than
guess, bumping to 3 would make every current reader refuse a file that is a strict superset of what it
already reads; so the field is added, the version is not moved, and `failures[]`'s `LIMIT` went 20 -> 40
because the group gained a dimension and a limit that silently drops causes is the defect being removed.

**`served`, added 2026-10-18, additive and not a version bump.** Who answered each room lane: `{day, week, window_hours}` or
`{error}` when the spend log could not be read (never an empty all-clear). `day`/`week` are `{lane: {ok, total, dominant, dominant_share, serves,
models[]}}` over the lane's successful calls (`ok`), the lane being the `model_group` without `-fbN`; `dominant` is a model family key
(`lane_served.family`: the same weights at two providers are one model) and `models[]` is `{model, ok, share, attempts, ids[]}`, the top three.
`serves` is true when the lane had enough successes and the dominant model enough share of them to count as served by it (`lane_served.MIN_OK`,
`MIN_SHARE`, the planner's own thresholds): a consumer must not read `dominant` of a lane whose `serves` is false. `families` maps every deployment
string seen to its family and `min_share` is the share that makes a model one consumer's dominant model, so a consumer holding only a model's name (a
room's own per-model count) can name its family. A consumer deciding where to send a failing room compares the dominant model of the model the room
failed on (its own count, else the lane it ran on) with that of the next lane: a lane served by the model the room failed on is not an escalation
(`rigcore.gateway.lane_served` / `room_served_family`). Freshness is the snapshot's own `written`: over six hours old, or none, is no evidence.

## 3. `/etc/litellm/guard.json`

Written by `model-guard`. **The lanes as an agent experiences them**, which is not what an HTTP status says:
a model can answer `200` with tokens that are not text, or write a tool call as prose, and both are failures
for an agent and successes for a status counter.

```
version           1
written           epoch seconds
lanes{}           per lane: verdict, seconds, served, detail, checked, evidence
  verdict         ok | slow | prose | garbage | dead
  evidence        "traffic" | "probe 8k" | "probe 25k"   - how it was decided
usable_lanes[]    lanes with verdict ok or slow
recommended_lane  the lane a consumer should use for agent work
recommended_unfit true when that lane answers but cannot carry a loop
paused_until      epoch: nothing answers; wait, do not start work
paused_reason     one sentence, for a human
floors{}          the quality floor per tier, as the policy has it
floor_original{}  where each floor started, so a restore cannot invent a number
actions[]         what this pass changed: deny | floor | floor-restore | pause | resume | alias
served{}          written by `model-plan` (additive, 2026-10-18): {written, day{}, week{}} per room lane - ok, total,
                  dominant, dominant_share, dominant_rating (the index's number for the model that served most), models[]
degraded{}        written by `model-plan`: lane -> why its head or its real server is not backed by the index (unrated,
                  under the lane's floor). A lane is marked, never silently filled with a model that clears nothing.
                  A run for some lanes only (`--lanes X`) replaces only those lanes' entries of `served` and `degraded`;
                  `model-guard` re-reads the file under the lock when it writes and keeps both keys as they are on disk.
```

Two rules a consumer must honour:

* **`paused_until` in the future means do not start work.** Not "retry harder" - the allowance is spent and
  the reset time is in the field.
* **`recommended_unfit: true` means hold too.** The lane answers; it will abandon a task in minutes. This
  rig's follower holds and says so; another consumer may choose differently, but it must choose knowingly.

## 3b. `/etc/litellm/health.json`

```
version           2
written           unix seconds
windows           {fast_minutes, slow_hours, min_attempts, broken_floor}
client_faults     {day, window, reasons{}, note}   failures that never left the proxy: ours, not a
                                                   provider's - a malformed header, a missing key
routes            { "<basket>|<model>": {
  basket, model
  ok_24h, attempts_24h, kinds_24h{}       the day: answers, attempts, failures by kind
  ok_window, attempts_window, kinds_window{}
  yield        answers / attempts          **what orders the queue**: a route that answers nothing is
                                           worth nothing, whoever's fault that is
  blame        broken / (answers+broken)   **what may rest it**: only failures the model or its
                                           endpoint caused
  blame_lower  the Wilson lower bound of blame, so a small sample cannot produce a verdict
  factor       0.5 + 0.5 * yield           what `model-plan` multiplies a score by
  ceiling      an upper bound on the input this route accepts, from a provider-side 413 only
  mean_completion, tiny_answers, answers_chat, answer_note
                                           the "answers but may not be working" signal
  rest_until, rest_reason, rests_today, rest_day
} }
```

The failure kinds are the log's own classification, not a text match: `throttled`, `too_big`, `payment`,
`entitlement`, `auth`, `gone`, `broken`, `other`. Only `broken` counts against a model.

A consumer must check `version` and refuse rather than guess. Version 1 existed briefly and was wrong in
two ways worth recording, because both are easy to reintroduce: it classified failures by regexing
`metadata::text`, where LiteLLM writes the *keys* `error_rate_limit_type`/`error_rate_limit_category` on
every failure - so every failure read as a rate limit and `broken` was unreachable; and its windows
compared a naive-UTC `startTime` against a local `now()`, so the 30-minute window selected nothing at all.

## 3c. `/var/lib/model-watch/report.json`

Written by `model-watch` on the host the gateway runs on, daily in this rig. **What a lane answered
with, as against what it is configured to answer with** - a chain that has silently fallen through to
its second choice is working by every status counter and is not what was asked for.

```
version           2
written           epoch seconds
day               "YYYY-MM-DD", the measurement's own day, so a consumer need not guess a timezone
gateway           the base URL that was measured
problems[]        one sentence each: a lane answered by something other than its primary, an alias
                  that is not in the config, a link that answers nothing, a chain that was pruned
throttled[]       rate-limited right now. Separate from problems on purpose: a spent allowance and a
slow[]            timed out.          dead model both stop work, but only one needs the chain changed
money[]           a paid alias past 80% of its ceiling today
lanes{}           per lane, what was measured:
  ok              true when the lane answered at all
  primary         the model configured first in the chain
  answered        the model that actually answered        (ok only)
  on_primary      answered == primary                     (ok only)
  kind, error     why it did not answer                   (not ok only)
  seconds         how long it took
deep              true when this pass swept every link in every chain, not only the lane heads
pruned[]          {alias, removed} - links dropped from a chain after two silent sweeps
always            true when a person asked for a report whether or not anything is wrong
```

A consumer must check `version` **and** that the fields it needs are there, because version 1 was not
one document. Until 2026-09-13 two tools were called `model-watch` and both wrote `"version": 1`: the
measurement above, and a pre-split copy on this rig's devtools host whose keys were `always checked
day deep fresh money problems quiet version written`. It carried no `lanes`, `gateway`, `throttled`,
`slow` or `pruned`, and it carried two fields the core has no business writing - `fresh`, a "not the
same complaint twice" list, and `quiet`, a command-line flag. Both are statements about an audience,
which §5 gives to the consumer. Version 2 is the shape above and nothing else.

## 4. Exit codes

Every core tool: `0` did something or found nothing to do, `1` could not read what it needed (no key, no
catalogue, no spend log). A tool never exits non-zero because a *model* failed - that is data, not an error.

## 5. What the core does not do

* It does not notify. `model-watch` measures and writes its result; sending that to Telegram, ntfy, Discord
  or a log is the consumer's job. This is deliberate - every rig has a different opinion about messengers.
* It does not know about tasks, rooms, worktrees, hosts or hypervisors.
* It does not reach out of its host. Files are written locally; carrying them anywhere is the consumer's
  transport (in this rig, `litellm-usage-push`).

## 6. Changing this contract

Add a field: no version bump, consumers ignore what they do not know. Change or remove a field, or change
what a value means: bump `version`, and say here what moved and why. A consumer that reads a version it does
not know must say so and stop, not guess.
