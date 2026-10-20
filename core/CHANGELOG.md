# Changelog

Changes to the gateway, the policy and the tools. Dates are when the change was measured, not when it was
written. Anything without a number behind it does not belong here.

## 2026-10-20 — the tool-call bench measures the routes a lane would take, not only the ones it already holds

* **`model-context-bench --candidates N` (with `--stale DAYS`, default 14; `--dry-run`).** Measured on one gateway: the nightly bench took its
  routes from the config alone (12 oldest of the lanes' own chains), so a model in no lane was never asked and never admitted - `lead` skipped a
  route "no measured or declared tool calls" that nothing had measured, one provider's own endpoint had answered 3/3 for three routes the planner
  still called unmeasured, and a verdict on an out-of-lane route 63 days old was never renewed. `modelplan.candidates` asks the planner's own
  gates (`eligible` for the room lanes, `lead_eligible` and the lead floor) which routes would stand in a lane with a tool call shown and have no
  current verdict; the bench takes the `N` best rated that pass the provider's pace and allowance (`spent_note`, `budget_gate`) and the paid
  switch, and says per route: measured, skipped with the reason, or not served. The rig's timer adds `--candidates 6`; core ships no timer for it.
* **A route the provider does not serve is dated and asked again after a back-off.** A 404/410, or a 400 that says there is no such model or no
  provider for it (`direct_attempt` now tags it before cutting the note: the words arrived after its 60th character), is filed as
  `not_served_when/_count/_note` (or read from `probe.json`'s verdict) and waits 2, 7, 21, 60 days with each consecutive finding; a verdict
  lifts it.
* **The planner counts a provider-direct tool call.** A route in no deployment cannot be asked through the gateway, so `tools_ok` can never be
  written for it. `tools_shown`, `lead_eligible` (which read only the catalogue's claim, whatever the message said) and `capability_carry` now
  take `tools_ok_direct` True where the gateway has no verdict; the gateway's verdict always outranks it and a direct failure bars nothing.

## 2026-10-20 — a provider's day starts where the provider says (`adapter.day_zone`), not at 00:00 UTC

* **`litellm/day_window.py`: one helper for the day an allowance is counted in.** Measured on one gateway the same day: the panel read «170 % of
  the daily quota» for a model its provider limits to 20 requests a day. The provider's day starts at midnight Pacific time (its documentation:
  «Requests per day (RPD) quotas reset at midnight Pacific time»), the gateway counted from 00:00 UTC; of the 34 calls counted today 13 were made
  between 00:00 UTC and Pacific midnight (the previous provider day), so the day held 21 answers (22 attempts), 110 %, and the planner and the
  parking tool had read a spent allowance while the provider still served. `day_window(provider, now)` gives `(start, end)` from the registry's
  `adapter.day_zone` (an IANA name, DST-safe: 23, 24 or 25 hours; absent = UTC, an unreadable zone = UTC); `adapter.day_zone_source` cites the page.
  Only the provider whose documentation names a zone has one; every other provider is the UTC day it was.
* **Every counter and reset reads it.** `model-daily-cap` (requests, tokens, outcomes per model in the model's provider's day; a parked model is
  dated by, and comes back with, the provider's date), `model-usage-json` (the allowance percent; rows gain `day_start`, `resets_at`, `day_zone`,
  `day_label`), `provider-state` (calls and failures today), `quota-watch` (counted windows start and reset at the provider's midnight;
  `quota_state.calendar_start/reset` take a zone), `quota_gate` (a per-day 429 holds until the provider's midnight; the fixed-offset fallback that
  named one provider is gone), `measured_rating` (its own call budget of the day). The owner's money ceiling (`paid_daily_usd`), the `paused:`
  dates, the probe budgets and the per-day reliability buckets stay UTC: they are the owner's day or our own pacing, not a provider's allowance.
* **A bound on `startTime` is naive UTC.** `quota-watch`'s three queries compared `startTime` with a bare `to_timestamp(N)`, which PostgreSQL reads
  in the session's zone (+03 on the measured gateway): its counted windows began three hours late. `day_window.since_sql` states the bound.

## 2026-10-19 — a route clearly worse by its rooms may lose the head inside the rating band (shadow first)

* **`outcome_rank` reaches across the 5-point rating band in one direction only.** Measured on one gateway the same day: `strong`, `review`,
  `reasoning` and `bulk` were headed by one route whose 9 rooms on `strong` merged none (the rest of the lane: 4 of 10). A route whose rooms
  are clearly worse than the rest of its lane (class 0: at least 8 rooms, the upper Wilson bound under the rest's rate) now sorts behind its peers
  inside the `TIE_WINDOW` band the head group is cut from, and `hold_head` releases such a live head after its dwell. A better class still
  never lifts a route over a higher rating, a rating outside the band always leads, and `shadow` (default) prints the heads it would change
  and moves nothing.

## 2026-10-19 — routes of equal rating are told apart by what their rooms achieved (shadow first)

* **`litellm/modelplan/outcome_rank.py`: the planner reads what a route's rooms came to.** Transport scores say a route answers; in one
  gateway's 30 days (106 rooms, 33 merged) the route that served most rooms of `code` served 35 of them and 10 merged, 8 were rotated
  off the lane, and nothing in the plan knew. A route is now judged against the rest of its lane (leave one out, Wilson interval, from 8
  rooms on) by `model-outcomes.json` (`since.lane_routes`: rooms, merged rooms, rooms rotated off) and, per model, by the first
  landed review round of each task (`route-verdicts.json`, carried beside it). The class (0, 1, 2) orders routes of EQUAL rating only,
  after the rating and before the prompt-cache class: it never lifts a route over a higher rating, never admits or refuses one, and a
  route with too few rooms keeps the middle class. Policy `outcome_rank`: `off`, `shadow` (default: `model-plan` prints the table and
  the head it would choose, no lane moves) or `apply`; see `docs/policy.md`.


## 2026-10-19 — a route whose tail is a small share of its calls may lead a lane at a time-box

* **The planner admits a route over the head bound as head when its link is cut at 45-60 s and the calls over the cut are a bounded share.**
  Measured in the spend log of one gateway, 7 days, the answering link's own seconds: the best-rated route for a lane answered 5,034 calls at p50
  7.8 s and p95 85 s, 12.9% of them over 45 s, so the 60 s head bound kept it off the head and a model rated 43.9 led. `modelplan.evidence.timebox`
  takes the shortest cut of 45/50/55/60 s that cuts at most `timebox_max_cut_share` (15%; policy or a lane's tier, 0 = off) of the route's calls, is
  over 4 x its p50, and leaves a step that falls (cut + 10 s) inside the bound: 45 s here, a step p95 of 49 s against 85 s. The head row is written
  with that `timeout` and `model_info.adapt.box`; `latency_plan` holds it there; `chain_deadline` stamps each cut on the answering row
  (`spend_logs_metadata.rig_box_cuts`, journal `box-cut:`) because a cut link leaves no failure row, and `model-reliability` counts the calls over each
  cut, the short and long output halves and the cuts (`_latency`). The proxy restarts once for the stamp (a callback is imported at start); the cut
  itself is read live. The tail of that route is mostly long generations (calls under 200 output tokens are over 60 s 2.6% of the time, of 1,500 and
  more 61%), so `timebox_min_stall_ratio` (default 0) lets a host ask for a stall only.
* **`lane_degraded` reads the lane's own floor.** It flagged a lane whose serving model was rated under a constant 55 while the plan admits a head by the
  lane's `min_quality` (derived 40.2 for the lane in question): a flag that contradicted the rule. `SERVED_MIN_RATING` is gone; `supply_audit` counts the
  pool at the floor.

## 2026-10-19 — a room stays on the model that holds its prompt cache

* **`litellm/room_sticky.py` pins a caller to the link of its lane that answered last, until that link fails.** Measured in the
  spend log of one gateway (litellm 1.99.0), 7 days, successful calls of the five room lanes: of 21,895 calls that followed another
  call of the same key, 3,970 (18%) were served by a different model - 72 with a failure row between the two, 1,448 by a fallback
  link, 2,450 by the lane's own group. The call after such a switch read 8-34 points less of its prompt from the provider's cache
  than the call after a call on the same model. The router chooses per request, and a head that hangs or answers 429 every other
  request sent every second request down the chain. Now the next request starts at the link that answered, with the rest
  of the chain behind it (also as its context-window and content-policy fallbacks); the pin moves after three falls among the last six
  answers, is released after 900 s on a fallback (the head is tried again), after 600 s unused and when a request that started at the
  pinned link failed altogether. It acts on keys named `room-*` (`ROOM_STICKY_CALLERS`, empty = off) and on lanes whose fallbacks are all
  their own `-fbN` links; see `install/hooks.env.example`.
  `litellm/lane_chain.py` is the chain reading `lane_wait` had inline. `litellm/room_switches.py` is the measurement: per lane, the
  calls that followed another model, with and without a failure before them, and the cache read after them (`usage.json`
  `room_switches`).

## 2026-09-13 — the report is version 2, and the first config spreads across providers

* **`/var/lib/model-watch/report.json` is `version 2`.** The number 1 had come to name two documents:
  this measurement, and an older copy of the same tool that ran beside its consumer rather than beside
  the gateway, whose key set was `always checked day deep fresh money problems quiet version written` -
  no `lanes`, no `gateway`, no `throttled`, no `slow`, no `pruned`, and two fields about an audience
  (`fresh`, `quiet`) that section 5 of [docs/contract.md](docs/contract.md) gives to the consumer. A
  consumer checking only the number could not tell them apart. Section 3c now describes the shape field
  by field, including what `lanes` contains, and says what the other document carried.
* **a spend read that failed threw away a finished measurement.** `model-watch` asks the proxy for
  `/model/info` a second time to fill the paid-ceiling section, after every lane has been called and
  before the report is written. The call was unguarded, so a proxy restarting underneath it - a repair
  pass writing a config, verifying it and restoring it - discarded the whole sweep. The spend section
  may fail on its own now; the guarded read at the top still exits 1, as section 4 requires.
* **`model-bootstrap` put every deployment on one provider and the agent lanes on a paid router.**
  Measured on a host with seven provider keys: 18 deployments, all on one aggregator, `reasoning` and
  `code` on its meta-routers, which answered `402 "This request requires more credits"` to the first
  real request. Three defects, all in that one file. The sort key had **no price term**, and `free` in
  the catalogue is a property of the *basket*, not the model - a meta-router's own claim is the sentinel
  `price_claimed: {"prompt": "-1"}`, "whatever the model I pick costs", which is not a price of zero;
  price leads the key now and anything unpriced is set aside while something claiming zero is available.
  The lane rotation shifted by one **row**, not one provider, so every fallback sat on its head's own
  provider; the pool is interleaved by basket before the lanes are cut, and a chain takes each step from
  a provider it has not used. And it read `tools_claimed or tools_ok` - `tools_ok` is a `bench.json` key
  that does not occur in the catalogue at all, and `tools_claimed` is written by two baskets of seven,
  so there were only ever two providers to choose between however well they were spread; the same claim
  under `tool_call` is read too. `configured()` now checks that a local ollama is listening before
  offering its models, a lane that had never once been reached before the `tool_call` fix.
* **`model-watch`'s `prune_dead` could remove the local floor, a keep-listed alias, or a chain's last
  link.** It dropped any alias failing two consecutive deep sweeps from every fallback chain that named
  it, with no exemption at all - the same defect a sibling rig found and fixed in its own copy of this
  tool (`model-prune` here already carried the three checks inline; only `prune_dead` was exposed).
  `lib/prune_guard.py` now answers "is this safe to remove" once, for both removers to share, and
  `prune_dead` asks it before dropping a link: never the local floor (`ollama`, `openai/local`,
  `hosted_vllm` in `litellm_params.model`), never anything in the quarantine `keep:` list, never a
  chain's last surviving route. Nothing removable exists in a fresh install, so this changes no live
  behaviour by itself - it closes the window before the first alias lands in that shape.
* **`tests/guard-state-machine.py` could not run from a fresh clone, and CI never tried.** It loaded
  `model-guard` from `/usr/local/bin` (only present after `install.sh`) and seeded its fixtures by copying
  `/etc/litellm/{providers,config}.yaml` (same problem); `checks.yml` compiled it and nothing more. It now
  loads the tool from this checkout and builds its own policy/config fixtures - matched to what
  `floors_of()`, `set_floor()`, `deny()` and `served_now()` actually parse, which is narrower than "valid
  YAML" (`deny()` splices on the literal text `"\ndeny:\n"`, which `policy/providers.example.yaml`'s
  `deny: {}` does not contain; `served_now()` requires the fallback list's `- model_name:` dash
  unindented, which `quickstart/litellm.config.yaml`'s hand-formatting is not - neither shipped example
  could stand in unmodified). Running it also surfaced two things static reading had not: `catalogue_key()`
  opens `/etc/litellm/model-catalog.json` as a second hardcoded live-host path the test now stubs around,
  and the test's own "nothing answers" fixture had drifted onto the read of `only_quota()` - a rate-limit
  detail on every lane, which is the one case the tool now deliberately does *not* lower the floor for -
  so its "dead" fixture no longer claims to be a 429. `checks.yml` runs it on every push and pull request.
* **A fresh install following its own example could not record its first automated deny.** `model-guard`,
  `model-refusals`, `model-daily-cap` and `litellm-unpin` all find `deny:` in the policy text and splice a
  new entry under it; `policy/providers.example.yaml` ships `deny: {}`, flow style, which none of the four
  could find. Confirmed directly, not just read: on a copy of the shipped example, `model-guard` and
  `model-daily-cap` printed a success line and wrote the file back **unchanged**, `model-refusals` was the
  one exception that already said so (`"the policy has no deny block"`), and `litellm-unpin` already
  printed its own miss. Worse, measured separately: `model-daily-cap` searched for the bare bytes
  `"deny:\n"` with no line-start anchor, which matched this file's own doc-comment line illustrating the
  fix (`"#   deny:\n"`) before it ever reached the real key - the entry landed spliced into `paid:`, a map
  of booleans, as a dict value, and the write still "succeeded". `lib/deny_anchor.py` now normalizes a
  flow-style `deny:` to block style and anchors on a real line start (`^deny:`) for all four to share, so a
  fresh install denies its first model on first use; verified by writing an entry to a copy of the shipped
  example with each of the four and confirming it lands under `deny:`, nowhere else, and the file still
  parses.

## 2026-09-10 — first published version

Carved out of a private tree that carried both this gateway and one person's infrastructure around it. What
was in that tree and is deliberately **not** here: a canvas, a Telegram bridge, an application host, a
hypervisor, a task-file workflow, an operational diary, and every address and container id belonging to
them. What travelled is the gateway, the policy, the catalogue and the watchdogs.

Four things were restructured on the way out rather than copied:

* **`model-watch` measures and writes; it does not notify.** It leaves
  `/var/lib/model-watch/report.json` (`version 1`, section 3c of [docs/contract.md](docs/contract.md)) and
  says nothing to anybody. Choosing a messenger is a deployment's opinion, and every deployment has a
  different one.
* **the same rule applied to the other five tools that had a notifier baked in.** `model-guard`,
  `model-refusals`, `model-repair`, `model-daily-cap`, `litellm-reload` and `litellm-snapshot` print what
  is worth saying - under systemd, the journal - and run `FREE_LLM_NOTIFY` with the text when a deployment
  names a command. Unset is a complete setup. `model-daily-cap` used to make that call outside a `try`, so
  on a host without the notifier the tool that removes models from the policy would raise
  `FileNotFoundError` right after changing it.
* **the policy ships as an example.** `policy/providers.example.yaml` has the same structure as a live one
  with illustrative baskets, capacities and limits. The real file lives at `/etc/litellm/providers.yaml` on
  the gateway host and is written by the watchdogs; nothing here overwrites it.
* **`model-score` takes a JavaScript runtime from configuration.** `SCORE_JS_SSH` and
  `SCORE_JS_CONTAINER`, with no defaults: with neither, and no local `node`, the `code` task is reported
  as unchecked rather than failed. Scoring a model zero because the harness is short a tool is a lie in
  the direction that matters most.

Two smaller corrections found while moving:

* `litellm.service` started `/root/.local/bin/litellm`, which only exists on a host where root ran the
  install. It now asks `command -v litellm`, and takes the port and bind address from `LITELLM_PORT` and
  `LITELLM_BIND` with the documented defaults.
* `model-daily-cap.timer` described itself as running every 20 minutes while its own
  `OnUnitActiveSec` said 30.
