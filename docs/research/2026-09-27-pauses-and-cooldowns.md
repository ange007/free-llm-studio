# Every pause, cooldown, park, pin, back-off and give-up in the rig: does it lift on success, or only on a timer, or never?

Measured 2026-09-27, read-write. Triggered by a canvas connection-reset that put a whole project on a
12 h hold. Read on `origin/main` and against live state on the gateway (LXC 104, `192.168.1.162`) and
devtools (LXC 109, `192.168.1.232`), reached from a worktree-isolated agent via
`ssh root@192.168.1.152 "pct exec <ct> -- <cmd>"`. Every host/file/live-state claim below was read this
session; none is inherited from an earlier note.

## Summary of the table

| lift behaviour | count | mechanisms |
|---|---:|---|
| lifts on success (checked, working before this audit) | 11 | LiteLLM router cooldown ceiling's *reader* (not the cooldown itself), `model-guard`'s daily pause, `model-daily-cap`'s `deny:` temporal/structural lifts, `litellm-unpin`, `model-repair`'s ordinary pin recovery, `wait_for_lane`, `refusal_streak_recover`, `reviewer_watchdog`, `canvas-lane-follow`'s pause file, `rig-vhost-nfs-guard`, `rig-mega-mount-guard` |
| **fixed this session** — was timer-only or never, now lifts on success (with the timer kept as fallback) | 3 | `model-daily-cap`'s `paused:` no-`probe` entries, `model-repair`'s pin past its own `until`, `bridge.py`'s orphaned `lane_wait` rows |
| sits out its full timer, by design, no cheap success signal exists to check | 2 | LiteLLM's own `CooldownCache` TTL (bounded to 900 s by `cooldown_bound.py`), `model-repair`'s `COOLDOWN_HOURS` skip-a-pass window |
| never lifts within one room/task, by design — hands to a person | 5 | `AUTO_FIX_ROUNDS_MAX`, `REVIEW_MAX_VOID`, `refusal_guard`'s switch limit + `told` flag, `STALL_REVIVE_TRIES`'s `gave_up` flag, `RECOVERY_LIMIT` |
| not a hold at all — a fresh check every call/run, nothing to get stuck | 8 | `rpm_gate`, `chain_deadline`, `local_window`, `budget_gate`, `rig-autodispatch`'s `MIN_HEADROOM`/purse gate, `ollama-floor`, `ollama-watchdog`, `canvas-watch`, `rig-backup-notify` |

**What was stuck right now, found live and fixed or filed:**

1. **`openrouter-free` paused since 2026-09-23, `retry_after: 2026-09-25`, still live 2026-09-27** — a
   provider-basket pause with no `probe` field could never lift (fixed, host 104).
2. **`reasoning` and `fast` pinned to substitutes since 2026-09-22, `until: 2026-09-23`**, five days
   overdue, while the models they replaced were already carrying real production traffic — a pin whose
   replaced route lost its own standalone alias could never lift (fixed, host 104; `review`'s pin, one
   day overdue, was caught by the same fix in the same run).
3. **A `lane_wait` row for a deleted conversation, 126 hours past its own one-hour bound** — nothing
   ever re-asked about a room absent from every list this bridge walks (fixed, host 109).
4. **`components/JQueryFormStyler-Modern` on a 12 h `rig-autodispatch` project cool-off**, set at
   06:20:57 UTC by a dispatch-endpoint refusal, found live still inside its window — the exact shape of
   the owner's report. Not fixed here (another agent owned `rig-autodispatch` for the duration of this
   audit) - and by the time a task file was about to be written for it, it already had been fixed: a
   concurrent commit (`8f12326` (archive: «fix: a dispatch failure only backs off the project it is actually…»), pushed while this session was mid-measurement) replaced the flat
   12 h/24 h cool-offs with `classify_dispatch_failure()` - an infra-transient failure (no HTTP response,
   or a 5xx from the endpoint's own side) now sets no cool-off at all, and only a genuine project-caused
   refusal (a 4xx) backs the project off, on an escalating 30/60/120/240 min ladder capped at 6 h. Live
   re-check at the end of this session (host 109, `/var/lib/rig-autodispatch/state.json`):
   `project_backoff: {}`, `project_cooloff`/`refused` gone entirely - the stuck entry is gone, resolved by
   that commit rather than by this one. See "Notes" below.

## The full table

Legend for **lifts**: **success** = a real answer/probe clears it before the timer; **timer** = only a
fixed duration; **never** = nothing in this rig removes it; **fresh** = there is no persisted hold at
all, every call/run re-decides from current facts.

### Gateway (LXC 104): LiteLLM router and its callbacks

| name | where | triggers on | how long | lifts | live state | risk |
|---|---|---|---|---|---|---|
| router deployment cooldown | `router_settings.cooldown_time: 60` in `config.yaml`, LiteLLM's own `CooldownCache` (`router_utils/cooldown_cache.py`) | a deployment's own failure, or `allowed_fails_policy.RateLimitErrorAllowedFails` (12) crossed in a minute | the provider's own `retry-after`/`cooldown_time`, clamped | **timer** (TTL-only; the router's cache has no success-driven early release, and a cooling deployment is excluded from routing so a normal call can never prove it healthy again while cooling) | none active (`/run/litellm/cooldowns.json`: `"cooldowns": []`) | low today - see `cooldown_bound.py` below for why the historic risk (19.8 days) is gone; a residual (≤15 min) gap remains and is filed as a task |
| `cooldown_bound.py` | `/etc/litellm/cooldown_bound.py`, wraps `CooldownCache.add_deployment_to_cooldown` | any cooldown the router would set, of any length | caps at `RIG_COOLDOWN_CEILING` = 900 s (15 min); the provider's own shorter asks (throttles ≤300 s measured) pass through untouched | **timer**, capped — this module is the *ceiling*, not a lift; nothing here shortens a held cooldown early | ceiling in force, 0 currently clamped | none measured today; historically a single clamp saved 19.7 days on 4 deployments |
| `rpm_gate.py` | `/etc/litellm/rpm_gate.py` | a room/bridge call whose whole fallback chain is rpm-saturated | up to `RPM_WAIT_MAX` = 30 s, polling every `RPM_WAIT_POLL` = 0.5 s | **fresh** — no persisted state; every call re-asks the router's own live counters, waits at most once, then falls through | idle (0 waits in the last digest) | none; fail-safe by construction (any internal error returns the call unchanged) |
| `chain_deadline.py` | `/etc/litellm/chain_deadline.py` | one request's whole fallback walk | `CHAIN_DEADLINE_SECONDS` = 240 s wall clock for the *whole* chain, `CHAIN_MIN_LINK_SECONDS` = 20 s per new attempt | **fresh** — a per-request clock stamped in call metadata, thrown away with the request; nothing persists between calls | n/a (per-request) | none; never refuses a first attempt |
| `local_window.py` | `/etc/litellm/local_window.py` | a context-window lookup LiteLLM's pre-call check cannot resolve (`ollama_chat/`, `openrouter/openrouter/free`) | n/a — not a hold at all, it registers missing `model_cost` entries | **fresh** — recomputed from the live router's `model_list` on `async_pre_call_hook`, cached only until the router object changes | 0 missing keys currently (registers on demand) | none; a context-window fix, not a pause mechanism - included here only because it was named in scope |
| `model-guard` daily pause | `/usr/local/bin/model-guard` → `guard.json` | all four agent lanes (`code/review/reasoning/plan`) unusable or unfit, `fit_usable()` empty | until `next_reset()` (next UTC midnight) | **success** (already fixed before this audit) — every pass while paused spends one cheap probe of the recommended lane and lifts **early** the moment it answers `ok`/`slow`, with the calendar reset as fallback | `paused_until: 0` (not paused); all 4 lanes `ok` | none currently; this is the reference design the fixes below now match |
| `model-guard` quality floor | same file, `min_quality` in `providers.yaml` | nothing above the current floor answers a full-size request | one step down per `floor_window` (until next UTC reset); one step up per day, only when all 4 lanes are `ok` | **timer** for the restore attempt (once/day cap, deliberately - see the file's own note on thrash from restoring every pass); the *lower* is itself gated to once per window | `floors`: all agent tiers at 60 (their starting point); `floor_original` matches; nothing currently lowered | low; explicitly rate-limited by design after a measured thrash incident |
| `model-daily-cap` — `deny:` temporal entries | `/usr/local/bin/model-daily-cap`, `current_blocks()`/`drop_block()` | a model's daily request/token allowance spent | until the provider's day rolls over (date compare every ~30 min pass) | **success** *and* **timer** — the date-based drop runs unconditionally every pass (`for model, day in current_blocks(...): if day != today: drop`), and `--recheck` (nightly) additionally lifts a `structural` deny early on 20+ successes across 2+ days at 95%+ | 36 live `deny:` entries; **0 overdue** (checked live: no `recheck_after`/`until` in the past) | none found live; this path already worked correctly |
| `model-daily-cap` — `deny:` structural/capability/policy | same file | a route measured dead/incapable/owner-excluded | `recheck_after` narrows only; `capability`/`policy` **never** auto-lift (deliberately - see `LIFT_KINDS`) | **success** for `structural` only (evidence bar: 20 successes, 2+ days, 95%+, no all-fail day in the last 3); **never** for `capability`/`policy` by design | 0 overdue recheck dates found live | none; the asymmetry (narrow only, never widen on a guess) is the documented safety property |
| `model-daily-cap` — **`paused:` provider-basket entries** | same file, `check_pauses()` | a provider's shared daily allowance spent (`provider_budgets()`) | `retry_after` date | **was never** — `provider_budgets()` never wrote a `probe` field, and `check_pauses()` required one unconditionally: a due entry with none just logged a note and changed nothing, forever. **Fixed this session**: now lifts on the date alone when no `probe` exists (restoring the entry's own documented intent: "a spent window is a fact about a clock"), unchanged when a `probe` is present | **found live stuck**: `openrouter-free`, `retry_after: 2026-09-25`, unlifted for 2 days (~96 passes) — **lifted during this session** (see Fixes) | was high (silent, permanent, affects a major free basket); now none |
| `model-daily-cap` — refusal storms | same file, `refusal_storms()` | ≥200 failures in a day, <10% success share | a `temporal` deny, day rollover | **timer** (same date-based drop as any temporal deny) | 0 live storms today | none |
| `model-daily-cap` — primary probes | same file, `probe_primaries()` | a tier primary answers 429 on a direct probe | a `temporal` deny, day rollover | **timer** | 0 live | none |
| `model-repair` — tier substitution pin | `/usr/local/bin/model-repair`, `pin()`/`recover_pins()` | a tier answers neither before nor after a re-plan | `until` = pin date + `PIN_DAYS` (1); `COOLDOWN_HOURS` = 2 skip-window applies only to a tier that could **not** be fixed | **success**, when a standalone alias (`owner`) still names the replaced route: probed every pass, lifted the instant it answers, with a probe-and-revert safety net | **found live stuck**: `reasoning` and `fast` pinned since 2026-09-22, `until: 2026-09-23`, **5 days overdue** — both replaced routes had migrated onto their tier's own live chain, so no standalone `owner` alias existed to probe, and the "leaving it to `until`" branch never actually checked `until`. **Fixed this session**; `review`'s pin (1 day overdue) was lifted by the same fix in the same live run | was high (3 of 5 pinned tiers silently stuck on a worse model for days); now none - live-verified: all three lifted and confirmed back on their planned model in the same run |
| `model-repair` — repair-failed skip window | same file, `COOLDOWN_HOURS` | a tier that could not be repaired this pass | 2 h, one skipped pass | **timer**, by design (a repair that *worked* needs no pause at all - "the next pass sees the tier answering and does nothing") | n/a today (`plan` sat one pass out this session, exactly as designed, then repaired next run) | low; explicitly the cheapest possible timer (skip once, not a ban) |
| `litellm-unpin` | `/usr/local/bin/litellm-unpin` | a `free_until` window on a pinned model has closed | n/a — one-shot: swaps the config to the chain's next link and denies the old model in policy | **success**-adjacent (acts the moment the date passes, on its own schedule; nothing to "get stuck" since it is not a hold, it is a one-time migration) | `state.json`: 2 historical swaps (`plan`, `review`), 2026-09-22, no pending work | none |
| `model-plan` deny/pause consumption | `/usr/local/bin/model-plan` | reads `deny:`/`paused:`/`pin_head:` at every `--apply --write` | n/a (a reader, not a holder of state) | inherits whatever `model-daily-cap`/`model-repair`/`litellm-unpin` decided | consistent with the above after this session's fixes | none independent of the writers above |
| `budget_gate.py` | `/etc/litellm/budget_gate.py`, used by `model-guard`'s sweeps | a scheduled sweep about to spend a provider's remaining daily allowance | n/a — refuses **that sweep only**, this pass | **fresh** — re-reads `model-daily-cap --remaining-json` on every call, no memory of a prior refusal | 0 provider currently gated (dry evidence: last digest showed no blocked lanes) | fails closed on an unreadable remaining-count (by design) |

### Local model (LXC 110)

| name | where | triggers on | how long | lifts | live state | risk |
|---|---|---|---|---|---|---|
| `ollama-floor` | `/opt/stacks/local-model` on 110, sits in front of Ollama | a load that would leave the host below `OLLAMA_FLOOR_MB` free | n/a — a 503 per over-budget request, nothing persisted | **fresh** — recomputed from `/sys/devices/system/node/*/meminfo` and `/api/ps` on every request | n/a (per-request) | none; every other request path is untouched |
| `ollama-watchdog` | `devtools-stacks/litellm/ollama-watchdog` (systemd timer) | a probe times out and isn't a floor-refusal | one `systemctl restart ollama` | **fresh** — every timer tick is an independent probe, no held state to expire | n/a | low (skips a restart when the 503 is `ollama-floor: refused`, not a wedge) |

### Devtools (LXC 109): the bridge (`bridge.py`)

| name | where | triggers on | how long | lifts | live state | risk |
|---|---|---|---|---|---|---|
| `recovery_budget` / `RECOVERY_LIMIT` | `recover_conversation()`, `RECOVERY_LIMIT = 4` | a quota/context/shape recovery spends one of 4 model-switch attempts per user turn (`last_user_stamp` scoped) | n/a — resets only on the **next user message** (a new "commission") | **never** within one turn once spent; **success**-shaped reset on a genuinely new turn | n/a live (no room currently at its limit) | by design; a room that burns 4 recoveries on one turn is meant to stop and report, not loop forever |
| `STALL_REVIVE_TRIES` / stall watchdog | `stall_watch()`, `STALL_REVIVE_TRIES = 2` | a room stuck `running` with no progress for `STALL_SILENT_SECONDS` (2700 s) or `STALL_ERROR_SECONDS` (600 s) after a published error | 2 revive attempts (interrupt→run), each with `STALL_PROOF_SECONDS` (600 s) to show progress | **success** clears the guard the instant real progress is seen (`_clear_stall_state` on any progress event); after 2 failed revives, **never** again for that room — `gave_up: True` is permanent, the room is stopped and its project claim released for a fresh dispatch | `stall_guard: {}` live - nothing currently stuck or given up on | by design; "gave up" hands the room to a person rather than looping, but see the orphan-leak class below for why any such per-cid dict needs its own reaper |
| refusal-streak guard | `refusal_streak_recover()`, `REFUSAL_STREAK_NEED = 4`, `REFUSAL_SWITCH_LIMIT = 2` | 4 consecutive refusal-shaped/empty agent answers | up to 2 lane switches, then a `told` flag stops spending steps on it | **success** — a single real answer clears the streak **and** the switch counter (`_clear_refusal_guard` on `streak == 0`); the `told` stop is otherwise **never** lifted for that room (by design, hands to a person) | `refusal_guard: None` (empty) live | low; already success-driven |
| lane-missing wait (`wait_for_lane`) | `recover_conversation()`, `LANE_WAIT_MAX = 3600 s`, backoff steps 30/60/120/240/480 s capped at 600 s | the room's lane alias is absent from the *running* router (a config/router desync, not a fleet fact) | up to 1 h, backing off between polls | **success** — resumes the instant the alias reappears in `litellm_tiers()`, checked on backoff; **timer** fallback at 1 h hands to the ordinary failure notice | **found live stuck**: one row, `since` 2026-09-22 11:54, **126 h** past its own 1 h bound, for a conversation the canvas had already 404'd with no goal record at all — `wait_for_lane()` was simply never re-invoked for a room absent from every list this bridge polls. **Fixed this session** (`reap_stale_lane_waits()`, applies the same bound directly, independent of anything else asking); live-confirmed cleared and the fix's own log line fired from the running process | was moderate (one leaked bookkeeping row, harmless in itself, but the same class could recur for any orphaned wait); now bounded every event-loop tick regardless of what else is polled |
| quota tier-switch (`next_tier_link`) | `recover_conversation()`, same `RECOVERY_LIMIT` budget | a quota-shaped error (`QUOTA_MARKS`) | n/a — a sideways move to a peer lane, verified (`switch_and_verify`) before counting against the budget | **success**-shaped (moves once, to a lane already measured usable); bounded by the shared `RECOVERY_LIMIT` above | n/a live | low; a failed switch (measured live before, "answers 200 and does nothing") is not counted against the budget |
| reviewer respawn | `reviewer_watchdog()`, `REVIEWER_STUCK_GRACE_MINUTES` | a reviewer conversation `error`/`idle` with no progress | one grace window, one retry, then retired | **success** clears the stuck markers on any status change away from `error`/`idle` (checked every pass, no memory of a stale stuck-since across a genuine recovery); after the one retry, the reviewer is retired and the parent's `review_cid` freed for a fresh attempt — **not** a permanent room-level stop, a fresh reviewer may start again | n/a live (no reviewer currently past its grace window) | low; already success-driven, and retirement frees rather than blocks |
| `REVIEW_MAX_VOID` | `review_refused()`, `REVIEW_MAX_VOID = 3` | too many reviewer starts on a branch produced no verdict | n/a — a hard refusal to start another reviewer on that branch | **never** automatically; a genuine "changes→fix→re-review" round (real `review_rounds` increments) does **not** count against this, only a void start does | n/a live currently over the limit | by design; explicitly not lifted by a timer - a branch this stuck needs a person, and the file's own comment names the alternative rule considered and rejected |
| `auto_fix_round` / `AUTO_FIX_ROUNDS_MAX` | `auto_fix_round()`, `AUTO_FIX_ROUNDS_MAX = 2` | a reviewer verdict of `changes`, automatic fix-and-resubmit loop | 2 automatic rounds per goal record | **never** within the same goal record (by design - the 3rd round is a person's call); a **new** goal record (re-dispatch) starts a fresh count | n/a live over the cap currently | by design |
| `_PENDING` / topic-alive caches | `_PENDING` dict, `TOPIC_ALIVE_TTL = 600 s`, `pending_action`/`conversation_status` (5 s/3 s TTL) | none - plain read caches | 5-600 s | **fresh** on every TTL expiry; a real send that proves a cached "alive" wrong invalidates it immediately regardless of TTL | n/a; no risk of a stuck cache observed | none; these are read caches, not holds |

### Devtools (LXC 109): host guards outside the bridge

| name | where | triggers on | how long | lifts | live state | risk |
|---|---|---|---|---|---|---|
| `canvas-lane-follow` | `/usr/local/bin/canvas-lane-follow`, `lane-pause.json` | `guard.json.paused_until` in the future | mirrors `model-guard`'s own pause (see above) | **success** — "the pause file goes away by itself" the moment `guard.json` reports `paused_until <= now`, read fresh every 15-min carry | not paused | none; a pure mirror of an already-fixed source |
| `canvas-watch` | `/usr/local/bin/canvas-watch` (systemd timer) | idleness proven from disk (event store), `MAX_UPTIME_HOURS = 24` | n/a — a restart decision, re-derived fresh every tick | **fresh** — no persisted "restart pending" state between ticks | n/a | low; explicitly rewritten after a false-idle restart killed 3 mid-step agents |
| `rig-backup-notify` | `/usr/local/bin/rig-backup-notify` (vzdump hook + `--check-stale` timer) | a backup phase abort, or the newest archive older than `--max-age-hours` (36) | n/a — notifies once per stale detection, re-checked fresh next timer tick | **fresh** | n/a | none |

### Hypervisor (`serv1`)

| name | where | triggers on | how long | lifts | live state | risk |
|---|---|---|---|---|---|---|
| `rig-vhost-nfs-guard` | `/usr/local/bin/rig-vhost-nfs-guard` (systemd timer) | a vhost/QEMU/RPC thread parked in the NFS/reclaim family, held `CONFIRM` samples | n/a — a live health read every tick | **fresh**; "it recovers out loud too: when a condition clears after an alert, one line says so" | healthy at last check | none; read-only, never touches the NFS mountpoint itself |
| `rig-mega-mount-guard` | `/usr/local/bin/rig-mega-mount-guard` (live on serv1, **not tracked in this repo** - see note) | the MEGA NFS mount absent/damaged/hung/empty | n/a — retries the mount every minute via its own timer, re-alerts every `RENOTIFY_SECONDS` while still broken | **success** — `alerted_at` clears and a recovery notice fires the instant a check reads `ok`; `failures` resets to 0 on the same check | 0 failures, not alerted, live | none observed; flagged only because it has no repo mirror to check parity against (see Notes) |

### rig-autodispatch (LXC 109) — owned by another agent for the duration of this audit, described not edited

**This section changed under measurement.** The project cool-off row below is the mechanism the owner's
incident is made of, and it was rewritten and deployed live by a concurrent commit
(`8f12326` (archive: «fix: a dispatch failure only backs off the project it is actually…»), "a dispatch failure only backs off the project it is actually about") while this audit was
in progress. What follows is the state as first measured, then the live re-check after that commit
landed; both are real, a few hours apart on the same day.

| name | where | triggers on | how long | lifts | live state | risk |
|---|---|---|---|---|---|---|
| task cool-off | `judge_task()`, `TASK_COOLOFF_H = 24` (env `AUTODISPATCH_TASK_COOLOFF_H`) | a task was dispatched at all, regardless of outcome | 24 h | **timer only** — "a machine does not re-send the same task the same day," no success check of any kind | not currently the live incident (see project back-off below) | low by design; a deliberate daily rate-limit, not a failure response |
| **project cool-off → project back-off** (superseded live during this audit) | `judge_task()` + main loop | *as first measured:* the dispatch endpoint refused the POST for **any** reason, including a bare connection reset, and could not tell that apart from a genuine per-project refusal. *As of commit `8f12326` (archive: «fix: a dispatch failure only backs off the project it is actually…»):* `classify_dispatch_failure()` reads the endpoint's own HTTP status first - no response at all, or a 5xx, is infra-transient and sets no cool-off; only a 4xx (a real preflight refusal naming this project) escalates it | *as first measured:* a flat 12 h (`PROJECT_COOLOFF_H`, env `AUTODISPATCH_PROJECT_COOLOFF_H`). *Now:* an escalating 30/60/120/240 min ladder, capped at `PROJECT_BACKOFF_CAP_H` (6 h) | *as first measured:* **timer only**, no success check of any kind. *Now:* **success** for the case that actually caused the owner's incident - an infra-transient failure (a connection reset, a timeout, a 5xx) sets **no cool-off at all** rather than a timer to sit out; a genuine project-caused refusal still escalates, and resets on the next successful dispatch into that project | **found live, matching the owner's report exactly, during this audit**: `components/JQueryFormStyler-Modern`, cooled off at 2026-09-27 06:20:57 UTC by a refused dispatch of `jqfsm-01-crlf-drift`, still present at first measurement (~18:3x UTC), ~20 min from its own 12 h expiring on the timer alone. **Re-checked at the end of this session** (host 109, after `8f12326`'s install, live md5 `eb3180fb` matching the commit): `state.json` now reads `project_backoff: {}`, and the old `project_cooloff`/`refused` keys are gone entirely - the stuck entry is gone, resolved by that commit, not by this one | was the mechanism behind the owner's report; **resolved**, concurrently, by another agent's own measured fix while this audit ran. The task this file would otherwise have filed for it (a design choice needing exactly this classification) was withdrawn as moot - see Notes |
| failure breaker | main loop, "last 3 rooms this scheduler dispatched all ended badly" | 3 consecutive bad-outcome dispatches | until `AUTODISPATCH_CONF` is flipped off→on, or by hand (editing the `breaker` state key) | **never** automatically — explicitly requires a person or a mode-flip, by design (a scheduler that keeps re-triggering its own breaker is the failure this guards against) | `breaker: {}` (not tripped) live | by design |
| `FAILURE_RETRY_COOLOFF_MIN` | main loop, 10 min | this scheduler's own last attempt failed/excepted | 10 min | **success**-shaped — `state.pop("last_attempt")` on a dispatch that actually worked, so a success needs no cool-off of its own; only a repeated failure re-arms the 10 min wait | n/a live (no recent failed attempt) | low; already asymmetric in the right direction |
| `told` dedupe | `tell(..., every_h=6)` | a repeated notice of the same kind | 6 h between re-notifications of the same event | **timer**, and correctly so - this is rate-limiting a human notification, not a routing decision | n/a live | none |
| paused-room release (`PAUSED_HOLD_H`) | main loop, 6 h | a room `paused` and silent | 6 h, then the project lock releases so a re-dispatch can continue the same branch | **timer**; the room itself is not touched, only the *lock* it was holding on the project | n/a live currently held | low; documented as deliberate ("nobody's work in progress must not hold the project for days") |
| lane-cooled-out refusal (`cooled_out`) | `judge_project()`, reads `usage.json`'s `cooldowns.lanes_out` | the router holds every deployment of a lane's whole reach in cooldown | mirrors whatever the gateway's own cooldown says (see `cooldown_bound.py` above) | inherits the gateway's own lift (a fresh read of `usage.json`, carried every 15 min by `litellm-usage-push`) | n/a currently cooled | none independent of the gateway side |
| `MIN_HEADROOM` / purse budget gate | `judge_project()`, `MIN_HEADROOM = 0.2`, `PURSE_MAX_PCT` | a lane's chain has no free provider left with 20%+ of its day, and no live paid fallback | n/a — a fresh per-pass computation from `usage.json`, never a persisted hold | **fresh** — re-decided from the current snapshot every 20-min pass, no memory of a prior refusal | 0 lanes currently gated | none; correctly refuses to "learn" a lane is bad from one snapshot |

## What is stuck right now (as of this measurement)

| what | since | age at measurement | fixed this session? |
|---|---|---:|---|
| `openrouter-free` paused, `providers.yaml` | 2026-09-23 | ~2 days past its own `retry_after` | yes — host 104 |
| `reasoning` pin (`ministral8` for nemotron) | 2026-09-22 | 5 days past its own `until` | yes — host 104 |
| `fast` pin (`cloud-fast` for deepseek) | 2026-09-22 | 5 days past its own `until` | yes — host 104 |
| `review` pin (`flash-lite` for glm-5.3) | 2026-09-26 | 1 day past its own `until` (caught by the same fix, same live run) | yes — host 104 |
| `lane_wait` row, cid `56a1145e-…` | 2026-09-22 11:54 UTC | 126 h past its own 1 h bound | yes — host 109 |
| `components/JQueryFormStyler-Modern` project cool-off | 2026-09-27 06:20:57 UTC | ~12 h at first measurement | resolved concurrently by another agent's own commit (`8f12326` (archive: «fix: a dispatch failure only backs off the project it is actually…»)) during this audit - see the table row above; not this session's fix |

Not found stuck, checked and clear: LiteLLM router cooldowns (`cooldowns: []`), `guard.json`
(`paused_until: 0`, all 4 lanes `ok`), `deny:` entries (36 live, none overdue on date or recheck),
`stall_guard`/`refusal_guard` (both empty), `rig-vhost-nfs-guard`/`rig-mega-mount-guard` (both healthy,
not alerted), `rig-autodispatch`'s breaker (not tripped).

## Fixes made this session

All three follow the pattern the operator asked for: keep the timer as a fallback, add the success
signal that was missing (or, for the pin, restore the ceiling the code already promised in prose but
never checked). Gateway changes went through idempotent patch scripts with parity, never a hand-edit of
`config.yaml`; the bridge change was written in place (never `os.replace` on its single-file bind mount)
and verified against the live container.

| file | host | patch script | live md5 before → after | repo md5 after | regression tests |
|---|---|---|---|---|---|
| `/usr/local/bin/model-daily-cap` | 104 | `rig/.a-provider-basket-pause-with-no-probe-never-lifts.py` | `f69dca35` → `8e2f902e` | `8e2f902e` (parity confirmed) | `tests/test_daily_cap_pause_lift.py` (4 tests) |
| `/usr/local/bin/model-repair` | 104 | `rig/.a-pin-past-its-own-until-never-lifts.py` | `48677da6` → `012ca52c` | `012ca52c` (parity confirmed) | `tests/test_model_repair_pin_ceiling.py` (4 tests) |
| `/opt/stacks/oh-telegram/bridge.py` | 109 | `rig/.a-lane-wait-outlives-its-own-hour.py` | `31400fb9` → `f222d26c` | `f222d26c` (parity confirmed) | `tests/test_lane_wait_reap.py` (3 tests) |

All 11 new tests: written first, shown to fail against the pre-fix source (`git show origin/main:<path>`
loaded into the same harness), then shown to pass against the fix. `rig/run-tests` (tiers 1-3) was run
before every install and after every change; the only failures throughout, before and after, are 7
pre-existing, unrelated cases in `tests/test_hygiene.py` and
`tests/test_ceiling_handover_keeps_one_branch.py` (present on `origin/main` already, not touched here).

**Proved on a real case, not only a dry run**, for all three:
- `model-daily-cap`: `--dry-run` showed `openrouter-free: would lift`, then a real run printed
  `PAUSE LIFTED: openrouter-free`, rebuilt `config.yaml`, and restarted the proxy (`Proxy restart: ok`).
  `providers.yaml`'s `paused:` section now holds only `cline_pass` (a permanent, dateless entry - correct).
- `model-repair`: `--dry-run` showed all three overdue pins would be tried off; a real run unpinned
  `reasoning`, `fast` and `review`, replanned each, and **live-verified** each tier back on its planned
  model (`reasoning is back on the planned model: 3.5s nvidia_nim/nvidia/nemotron-3-super-120b-a12b`,
  similarly for `fast` and `review`) - none needed the revert-if-broken path.
- `bridge.py`: the running container's own event loop logged
  `lane wait: 1 запис(и) простояли довше за свою власну годину (60 хв) і прибрані: 56a1145e` a few
  minutes after the restart, and `/data/state.json` confirmed the row gone.

**Gateway liveliness after both 104 changes** (checked after each install and again after the live
pin-lift run): `systemctl show litellm` → `ActiveState=active`, `SubState=running`; `/health/readiness`
→ 200; query-engine RSS 28-34 MB (no runaway Prisma engine); all 6 callbacks present in `config.yaml`
(`strip_thinking`, `rpm_gate`, `cooldown_bound`, `local_window`, `stream_deadline`, `chain_deadline`);
`model-plan --verify` clean both times.

**Not exercised live:** the model-repair fix's "put it back" revert branch (none of the three live pins
needed it - each answered fine unpinned) is proven only by the regression test's stubbed failure case,
not by a real occurrence this session.

## Tasks filed (design choices, not fixed here)

A task for `rig-autodispatch`'s project cool-off (the exact mechanism behind the owner's report) was
drafted while writing this up, describing it as the one design choice this audit could not make for
another agent's file. Before it was committed, a live re-check (prompted by `git fetch` picking up new
commits mid-session) found it already resolved: `8f12326` (archive) ("a dispatch failure only backs off the
project it is actually about") landed and was deployed to host 109 while this audit was running,
replacing the flat cool-offs with exactly the classification the draft task would have asked for. The
draft was withdrawn rather than filed - see the project cool-off row above for the measurement of both
the "before" and the "after."

- `docs/TASKS/proposed/rig-model-2026-09-27-a-router-cooldown-still-has-no-success-based-early-lift.md`
  - LiteLLM's own `CooldownCache` is TTL-only; `cooldown_bound.py` already bounds the worst case to 15
    minutes, but nothing inside the gateway process can prove a cooling deployment healthy again before
    its timer expires, because a cooling deployment is excluded from routing by the router itself. Closing
    this needs a second, deliberate instrument (a direct-provider probe wired back into the router's
    in-process cache) - the same shape of decision `rpm_gate.py`'s own docstring already declined to make
    without measurement, so it is filed rather than guessed at here.

## Notes on what was not changed

- `rig-autodispatch` was read, not edited, per the operator's instruction that another agent owns it for
  the duration of this audit; `TASK_COOLOFF_H` is described above exactly as measured live, and the old
  `PROJECT_COOLOFF_H` is described as first measured, then again after the other agent's own commit
  superseded it live during this session (see the project cool-off row above).
- `rig-mega-mount-guard` is live and healthy on serv1 (`/usr/local/bin/rig-mega-mount-guard`,
  `/usr/local/bin/rig-mega-mount-guard.bak-nothing-reboots-the-hypervisor`) but **has no mirror under
  `devtools-stacks/` in this repo** - `deploy_parity` cannot check it, and this audit could not compare it
  against a repo copy for the same reason. Worth its own finding, out of scope to fix here.
- `local_window.py` was included because it was named in scope, but it is not a pause/cooldown/give-up
  mechanism at all - it registers missing context-window metadata so LiteLLM's own pre-call check can
  read it; there is nothing in it to lift.
- `reliability.json` and `providers-state.json` are rolling measurement snapshots, fully overwritten on
  each generation - they describe current health, they do not themselves hold anything paused, so there
  is no "lift" question to ask of them.
