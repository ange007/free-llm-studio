# The contract between the core and anything built on it

This repository is a gateway and the tools that decide what a lane means. Everything a deployment builds
around it - a canvas, a panel, a Telegram bridge, an application host - is that deployment's own opinion
about how to use it, and none of it is required or present here. This document is the seam: what the
gateway promises, in what shape, and what a consumer may rely on.

Everything below is versioned by `version` in each file. A consumer must check it and refuse rather than
guess: a missing field is a bug, a bumped version is a decision.

Current: **version 1** for `usage.json` and `guard.json`, **version 2** for `health.json` (2026-09-08)
and **version 2** for the `model-watch` report (2026-09-13). Section 5 gained the notice hook's command line, `hooks.env`
and `lib/env.py` on 2026-10-18; that is additive, so no file changed version.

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
* the Anthropic tier names (`claude-opus-5`, `claude-sonnet-5`, `claude-fable-5`, `claude-haiku-4-5`, and the 4.5/3.5 spellings)
  map onto `reasoning`, `code` and `fast` so unmodified Anthropic clients work.

A reply may open with a `thinking` block: the free heads reason out loud, and the answer is in the `text`
block after it.

**Keys.** The master key stays on the gateway host. A consumer gets a virtual key with its own model list,
rate limit and budget (`workstation-key` issues one). A key naming a model outside its list gets `403`; over
its budget it stops. This is what makes it safe to hand the endpoint to a laptop.

## 2. `/etc/litellm/usage.json`

Written by `model-usage-json` (every 15 minutes is a sane schedule, but the schedule is the consumer's).
What was spent, on what, and against which ceilings.

```
version        1
written        epoch seconds
hour, day      {"rows": [...], "totals": {...}}   the spend log, grouped
  rows[]       alias, served, calls, failed, avg_s, tok_in, tok_out, spend
history[]      hour, calls, failed, tok_in        25 hours, for a chart
failures       {"hour": {...}, "day": {...}}      counts by error class
limits         band, caps, paid, purse, rows
  rows[]       lane, kind, known, enabled, percent, ceiling_percent, resets_at, note
allowances[]   provider, policy_name, served_as, free, enabled, calls, failed,
               tok_in, percent, day_capacity, request_cap, rpm, source,
               day_start, resets_at, day_zone, day_label   (added 2026-10-20, no version bump)
error          "" when the read succeeded
```

`resets_at` is what a consumer should show instead of inventing a countdown: allowances reset on the
provider's clock, not ours.

An allowance row counts `calls` and `percent` in the provider's own day: `day_start` and `resets_at` are the epochs of its midnight,
`day_zone` the IANA zone the registry gives it (`adapter.day_zone`, with the page that says so in `adapter.day_zone_source`; null = UTC, the
default) and `day_label` the same in words. A provider whose allowance resets at midnight Pacific time is counted from there, not from 00:00 UTC. Every reset, pause and "today" of the core is read from the same helper (`litellm/day_window.py`): a `paused:` entry's `retry_after` is a date of the provider's calendar, a per-day hold ends at the end of its day, and a zone with summer time has days of 23 and 25 hours. `adapter.day_zone` may also be `rolling:<hours>`: an allowance counted over the last `<hours>`, which has no calendar date (its date key is the UTC date).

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
```

Five more keys are written by `model-plan`, not by `model-guard` (which keeps them when it rewrites the file): `served` and `degraded` (who answered each
lane over 24 h and 7 days, and which lane's head or real server the index does not back) and

```
lane_floors{}     version 1; written (epoch seconds); lanes{}: per lane, the floor the planner admits a head by
  floor           the rating a head must reach (`min_quality`), null when the lane has none (too few rated routes)
  category        the rating it is read in (overall, agentic, coding, reasoning)
  source          pinned (a number the policy or the shipped default states) | derived (this run's quantile of the pool) | none
  why             the sentence the planner's report prints
```

and, written by `model-plan` the same way:

```
lane_roles{}      version 1; written (epoch seconds); lanes{}: per lane of the role table, whether a person's own tool may call it
  client          agent (an agent loop with tool calls) | think (a hard question, a few calls) | quick (a short chat, no tools) | no (closed to clients)
  shape           loop | decisive | single_shot
  tools           true | false | null (no rule)
  category        the rating the lane is judged on
  why             the sentence that says why the lane is open or closed, from the role's own fields
  patience        seconds a person's client waits on the lane (its chain ends inside them), null for a room's 300 s
  rooms           false: a room's key may not call the lane (`room_gate`), true otherwise
  paid            any | tail (only behind every free row) | no: where a priced row may stand on the lane
  paid_by_design  true: no free model is expected on the lane
  steps           true: a call is a room-sized agent conversation
  few_calls       true: one completion per call, a few a day
  pools[]         the pools (below) the lane is in
pools{}           {pool: [lane, ...]}, each in the pool's own order (a caller that takes one lane takes the first): work (a room works a task on it and is
                  moved between them sideways), start (where a room starts when nothing routed it), escalation (the rung a work-lane room escalates to),
                  resolver (where a conflict resolver works), presiding (the strong single-shot lane), review (every lane a review may run on, preferred
                  first), static_review (a review round's rotation), paid_rung, last_resort (the pay-as-you-go queue), and from the role fields:
                  agent_review (the review lanes a room runs steps on), loop (a room's own agent loop), client, paid (paid is not `no`), paid_by_design
```

and, written by `model-plan` after each config it writes:

```
lane_order{}      version 1; written (epoch seconds); lanes{}: per lane of the config, its links in the order the config holds them, head first
  alias           the row's `model_name` (the lane, then `<lane>-fb1`, ...)
  provider        the account the row is filed under, null when nothing names one
  model           the row's `litellm_params.model`
```

usage.json `lead.queue` and `last_chance.queue` list the lane's providers in this written order (`place` 1 = the head's provider, `order` the policy's number), then a
marked provider with nothing written (`place` null).

A client key's `models` are the lanes whose `client` is not `no`. Every `model_list` row also carries `model_info.client` (its lane's value) and `model_info.price_class`
(`free` | `included` | `priced` | `unknown`, from `identity.price_class`; `unknown` is never free, and an `included` row is written at cost 0 like a free one).

A row a new room of its lane may start on (`room_start`, docs/policy.md) carries `model_info.room_start` (`{equal, rating, outcome, thompson}`: the weight of
each mode, every one > 0, and `beta: [a, b]`, the link's Beta posterior of its merge share on the lane); a lane not spread carries none, and its absence
means "the head, as before". A request the rule covers carries `spend_logs_metadata.rig_room_start` on its spend-log row: `mode` (equal | rating | outcome
| thompson | off), `home` and `home_model` (the link the room comes back to), `start` (the group the request was started at), `fit` (how many links the set
had), `first` (true when the room had no pin before it), while `outcome` or `thompson` is shadow `shadow` and `shadow_model`, and under `thompson` `draw`
(the draw of the link picked, or picked in shadow). All of it is additive. The planner reads the posterior's evidence from the outcomes store
(`model-outcomes.json`, carried from the devtools host): `since.lane_starts[lane][route]` = `{rooms, merged_rooms}` - each room of the lane counted for the
route it STARTED on, deleted rooms included - when the store carries it, else `since.lane_routes` (the route that served most of the room). On a spread lane `served`'s dominant model is no longer expected to hold half of the calls: a
reader that asks "does the lane's planned set serve it" sums the shares of the set's models (`lane_served.serves(row, families)`); the `degraded`
flag means what it meant.

`floors{}` above is the policy's pins as `model-guard` steps them; `lane_floors` is the number each lane is actually held to, derived floors included
(`code`, `review` and `reasoning` carry no pin). A reader that needs one lane's floor reads it here and treats a file older than a day as absent.

Two rules a consumer must honour:

* **`paused_until` in the future means do not start work.** Not "retry harder" - the allowance is spent and
  the reset time is in the field.
* **`recommended_unfit: true` means hold too.** The lane answers; it will abandon a task in minutes. This
  is what "answers but cannot carry a loop" means. A consumer may choose differently - but knowingly.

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
                                           endpoint caused (`broken`, `empty`, `hung`)
  blame_lower  the Wilson lower bound of blame, so a small sample cannot produce a verdict
  factor       0.5 + 0.5 * yield           what `model-plan` multiplies a score by
  ceiling      an upper bound on the input this route accepts, from a provider-side 413 only
  mean_completion, tiny_answers, answers_chat
                                           the short answers (`tiny_answers` are the short `empty` ones);
                                           `answer_note` is no longer written (2026-10-26)
  client_gone_24h                          calls the client hung up on while an earlier link held
                                           them: charged to nobody (optional)
  rest_until, rest_reason, rests_today, rest_day
} }
```

The failure kinds are the log's own classification, not a text match: `throttled`, `too_big`, `payment`,
`entitlement`, `auth`, `gone`, `broken`, `other`. Two more come from rows the log calls `success`: `empty` (3
tokens or fewer back for a question of 2000 or more, from a text model, or an answer that is a tool call written as text when the request offered tools: the gateway stamps it `spend_logs_metadata.rig_text_tool_call`) and `hung` (the client hung up with
nothing back while this route's own link held the call). `broken`, `empty` and `hung` count against a model.
A failed attempt that was followed by another leaves no row of its own in the spend log; the gateway stamps it
on the request's row (`spend_logs_metadata.rig_failed_links`) and its `broken` ones count for the route that
failed. All of this is additive under version 2: new kinds in the open `kinds` maps, one optional field, and
`answer_note`, which was only ever written for an outlier, is no longer written.

A consumer must check `version` and refuse rather than guess. Version 1 existed briefly and was wrong in
two ways worth recording, because both are easy to reintroduce: it classified failures by regexing
`metadata::text`, where LiteLLM writes the *keys* `error_rate_limit_type`/`error_rate_limit_category` on
every failure - so every failure read as a rate limit and `broken` was unreachable; and its windows
compared a naive-UTC `startTime` against a local `now()`, so the 30-minute window selected nothing at all.

## 3c. `/var/lib/model-watch/report.json`

Written by `model-watch`. This is the file the split is *for*: the measurement is here, and nothing in this
repository sends it anywhere.

```
version          2
written          epoch seconds
day              "YYYY-MM-DD", the measurement's own day, so a consumer need not guess a timezone
gateway          the base URL that was measured
problems[]       one sentence each: a lane answered by something other than its primary, an alias that
                 is not in the config, a link that answers nothing, a chain that was pruned
throttled[]      rate-limited right now. Separate from problems on purpose: a spent allowance and a
slow[]           timed out.          dead model both stop work, but only one needs the chain changed
money[]          a paid alias past 80% of its ceiling today
lanes{}          per lane, what was measured:
  ok             true when the lane answered at all
  primary        the model configured first in the chain
  answered       the model that actually answered        (ok only)
  on_primary     answered == primary                     (ok only)
  kind, error    why it did not answer                   (not ok only)
  seconds        how long it took
deep             true when every link in every chain was swept, not only the lane heads
pruned[]         {alias, removed[]} - links taken out for being dead twice running
always           true when `--always` was passed: a person asked for a report even if nothing is wrong
```

Two rules for a consumer, both learned the expensive way:

* **`throttled` is not `problems`.** A spent allowance and a dead model both stop work; only one of them
  means the chain has to change, and only one is worth waking somebody for.
* **check `written` before believing it.** A report older than the schedule means `model-watch` is what
  needs looking at, not the models.

A consumer must check `version` **and** that the fields it needs are there, because version 1 was not
one document. Until 2026-09-13 two tools were called `model-watch` and both wrote `"version": 1`: the
measurement above, and an older copy that ran beside its consumer rather than beside the gateway, whose
keys were `always checked day deep fresh money problems quiet version written`. It carried no `lanes`,
`gateway`, `throttled`, `slow` or `pruned`, and it carried two fields the gateway has no business
writing - `fresh`, a "do not say the same thing twice" list, and `quiet`, a command-line flag. Both are
statements about an audience, which §5 gives to the consumer. Version 2 is the shape above and nothing
else, and `lanes` is the field that tells the two apart: validating only the fields you happen to read
is how one number came to mean two shapes.

## 4. Exit codes

Every core tool: `0` did something or found nothing to do, `1` could not read what it needed (no key, no
catalogue, no spend log). A tool never exits non-zero because a *model* failed - that is data, not an error.

## 5. What the core does not do

* It does not notify. `model-watch` measures and writes its result; sending that to Telegram, ntfy, Discord
  or a log is the consumer's job, and every deployment has a different opinion about messengers. Where a
  tool has something worth saying it calls `notify.notify(text, source, ...)` of `lib/notify.py`, which does
  one of two things. The settings below are the consumer's, kept in `/etc/litellm/hooks.env`; unset is a
  complete setup.

  **The hook.** `FREE_LLM_NOTIFY` names an executable, and it is run as

  ```
  $FREE_LLM_NOTIFY --quiet --source NAME [--urgent] [--severity S] [--kind K] [--category C] [--markdown] [--no-hold] TEXT
  ```

  `--source` is the tool that spoke, `--severity` and `--kind` classify the notice, `--urgent` asks it not to
  be held back, `--no-hold` that a repeat of an identical text is not suppressed, `--markdown` that TEXT is
  markdown. The hook may ignore an option it does not know (that is how this section grows without a
  version), reads nothing from stdin, and must exit `0` when it kept the notice. It has 60 seconds.

  **No hook.** The notice is appended as one JSON line (`v`, `at`, `source`, `urgent`, `text`, and
  `severity`, `kind`, `category` when given) to `FREE_LLM_NOTICES` (default `/var/lib/free-llm/notices.jsonl`);
  when that cannot be written, to stderr, which a systemd unit sends to the journal. Nothing leaves the
  host. A hook that is named but missing, not executable, slow or failing does not lose the notice: it is
  recorded the same way, with the reason in `hook_error`.

  **Where a setting lives.** A tool reads a setting through `lib/env.py` - `setting(name, default)` - which
  answers from the process environment, else from `hooks.env`, else the default. An empty value is an unset one
  (`first_set`: `NAME=` falls through to the next source and the default; `FREE_LLM_NOTIFY=/bin/true tool` silences the hook for one call). `hooks.env` is `KEY=VALUE`
  lines and `#` comments, with an optional `export `, one pair of quotes around a value, and no expansion, so
  that systemd can load the same file (`EnvironmentFile=-/etc/litellm/hooks.env`, which every core unit
  does) and a bash tool can `source` it. Keys and tokens do not belong there; they stay in `/etc/litellm/.env`.
  `FREE_LLM_ETC` and `FREE_LLM_LIB` move the directory of `hooks.env` and of the shared helpers, for a test
  or another layout. The keys the core reads today: `FREE_LLM_NOTIFY`, `FREE_LLM_NOTICES`,
  `FREE_LLM_CONTEXT_METER` (a file of measured request sizes for `model-budget`), `SK_MCP_URL` (where
  `model-score` looks for a JS runtime).

  A core unit carries no `OnFailure=`: a consumer that wants one adds it with a drop-in
  (`/etc/systemd/system/<unit>.d/`). When a consumer needs a behaviour the core hard-codes, the core makes it
  a key with a generic default; a consumer never patches a core file.
* It does not know about tasks, worktrees, hosts or hypervisors.
* It does not reach out of its host. Files are written locally; carrying them anywhere is the consumer's
  own transport.

## 6. Changing this contract

Add a field: no version bump, consumers ignore what they do not know. Change or remove a field, or change
what a value means: bump `version`, and say here what moved and why. A consumer that reads a version it does
not know must say so and stop, not guess.
