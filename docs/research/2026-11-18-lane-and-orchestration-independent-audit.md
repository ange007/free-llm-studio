# Independent audit of the lane/model selection and orchestration logic (2026-11-18)

Scope: the decision logic that picks a lane or a model for a room, and the orchestration around it,
in `devtools-stacks/rig-core/rigcore` (studio) and `litellm/` (core). Purpose: verify, before the
six-phase fl-orchestrate-style integration (Assessment, durable run state, gates/handoff, per-run
budget, lane auto-react, measurement), that the changes can only improve the system and not break
its lane/model routing.

Method: read-only code reading, tracing every lane/model decision to its single owner, cross-checked
against the measurements already in `docs/research/` and `measurements/`. No host was modified.

## 1. What holds (verified)

### Lane and model selection has one owner, and it is rules over models

- `rigcore/common/ladder.py` is the single decision point: "the rung is decided here and nowhere
  else" (`pick_lane` :372, `next_step` :519, `first_lane`/`heir_lane`/`next_lane`, `lane_model`).
  A first rung can never be `paid`, `last-chance` or `lead` (`routable`, line 124); a lane name is
  read as a role, never a provider or a model (`base_lane`, `STRONG_CLASS`).
- Where a task STARTS is decided by measured work, by rules only: `rigcore/scout.py`
  `work_size`/`work_route_of`/`route` (lines 439-555): small -> code lane, medium -> `strong` as the
  first rung, large -> split. The triage that decides "may go to a room as it is" is likewise rules
  only (`scout.triage`, lines 582-619) and is measured: "a task of at most 3 files WITH a `check:`
  finishes in 10-60 calls on whatever model answers; big unstaged tasks burn hundreds of millions of
  tokens" (2026-10-05).
- The one model-assisted step before a room (the plan, `rigcore/roomplan.py`) is asked only of
  lanes the router config says are free all the way down the chain (`plan_lanes_of`, line 41;
  `laneread.router_lane_is_free`); a paid, last-chance or presiding lane is never asked.
- Escalation is evidence-driven: one counted rejection moves the next attempt up a rung
  (`FAILED_ROUNDS_PER_SWITCH=1`, `MODEL_FAIL_LIMIT=1`); a lane that failed the task once is never
  taken again; a rung served by the model the room already failed on is skipped as no escalation
  (`same_served_model`, line 336; measured: `strong` 96% one model that also served `code` -
  rig-bridge-2026-10-04, and the 2026-10-18 triage M5).
- The ladder is bounded and ends by design: stage `code -> strong -> [peer strong-class] ->
  last-chance (one) -> re-split (max `CUT_DEPTH_MAX=2` cuts) -> park/owner card`; a whole task
  `own -> strong -> split` (ladder docstring, `build_ladder` line 200, `end_rung` line 113).

### Money is guarded in three independent layers, and exhausted budget blocks, it never asks

1. `ladder.money_rung`: only a stage the splitter can no longer cut gets the money rung at all.
2. `lanes.last_chance_money` (lines 418-440): the lane must be listed and working, and the daily USD
   ceiling of its deployments must not be spent; "money that cannot be read is not a yes".
3. The gateway's own `last_chance_gate` (core): a `last-chance` request is admitted only by the
   ladder's own key alias (`LAST_CHANCE_CALLERS`, default `last-chance,last-chance-*`), 403 and
   logged otherwise; fail-closed - an error in the hook REFUSES. The key carries its own
   `max_budget`, and the paid purse pacing (`quota_gate`) refuses at call time.
   When the switch is refused the stage is parked at once with the reason
   (`rotate_worker` lines 558-572) - nothing is re-sent on the failed lane, no human is asked.
   This matches the free-first requirement exactly.

### "Free" is read from data, never from a name

`ladder.deployment_class`/`lane_is_free` (lines 161-197) read the planner's `price_class` stamp;
`included`, `priced` and `unknown` all count as money for a money rule; a lane is free only when
EVERY deployment behind it (including fallback links) is free. The studio reads the core's published
`guard.json` through one module (`rigcore/common/laneroles.py`), and a test pins every fallback
equal to the pinned core's pools, so a core rename fails the suite before it ships.

### The dispatch gate is fail-closed per task

`host-scripts/rig-autodispatch` + `rigcore/dispatcher/`: every unknown is a refusal (mode default
`dry`, snapshot version and age checks, cooldowns, holds, purse, `budget_ok` at laneread.py:241). The
lane is priced TWICE: the default lane once for the run, and the candidate's OWN lane per task
(`pick_with_lane_gate`, lines 373-410, up to `LANE_GATE_TRIES=4` candidates). A tick has ONE time
budget (`TICK_BUDGET_S` from the unit's `TimeoutStartSec`) and AT MOST ONE planning model call
(`scouting.py` lines 21-68, the `called` flag) - a slow lane cannot hold the tick (measured: 19
systemd kills in 15 h before this).

### State is durable enough for what it is

Goal records: one JSON per room, written under a per-goal lock with `atomic_write`
(`rigcore/records.py` `save_goal`/`recall_goal`). Task files (routes, plans, stages, parks) are
committed to git by the rig in one commit per decision (`before_room`, `commit_files`); a plan made
but not committed is kept in state and committed next tick without re-asking. Parks live in one
store (`rigcore/common/parked.py`). Ladder history is split from the heir's own ladder
(`ladder.split_record`, 2026-10-18 incident) so a predecessor's failures never spend the heir's
rungs.

### The core's Task Assessment door is a sound contract

`litellm/task_assessment_http.py`: bearer auth fail-closed (no token -> 503, wrong bearer -> 403
and the engine is never called after a refusal), byte bounds checked BEFORE the body is read
(16 KiB request / 128 KiB answer), `task` capped at 8000 chars, one shared in-flight bound (4, no
queueing, 429), server deadline SHORTER than the client's (heuristic 5 s < 6 s), stable error codes,
`heuristic` mode never calls a model (deterministic, fast), `auto` degrades to heuristic with
`metadata.fallback_used`.

## 2. Findings and risks before the phases start

### R1 (blocker for F1): the assessment door is reachable only from 104

The door binds `127.0.0.1:4100` by default (`ASSESSMENT_HOST`, line 441) on the gateway host (LXC
104). The studio host (109) reaches the gateway only through `LITELLM_URL` (port 4000) and
`rig-api` (port 4010, `devtools-stacks/host-scripts/rig.conf`). There is no path from 109 to the
door today.

Options:
- **(a) A second narrow route in `rig-api`** (recommended). `rig-api` is "the gateway's only
  inbound control surface", token-authenticated (`/etc/litellm/rig-api-token`, shared with 109),
  LAN-bound, and already carries one non-signin narrow route (`POST /spend-window`). A
  `POST /task-assessment` that forwards to `127.0.0.1:4100` with the assessment token read
  from the gateway's own `/etc/litellm` (the token never crosses the network), the same byte
  bounds, the same stable error codes passed through, and a bounded timeout, fits the existing
  design. The client on 109 authenticates with the rig-api token it already holds.
- **(b) Bind the door to the LAN** (`ASSESSMENT_HOST` in hooks.env). Rejected: it makes a fourth
  listening port on a host whose posture is "it has always answered nothing from the network", and
  it means carrying the assessment token onto 109.

F1 must include the transport; a client module that cannot reach its server is a no-op.

### R2 (before F3): the "review loop cap of one fix cycle" is based on stale data

The gap "cap the review loop at 1 fix cycle (66% reject, does not converge)" comes from
`2026-10-03-independent-orchestration-review.md:32-34` (66% of rounds reject, 6% of rejections
followed by ok, 0 of 39 rejected rooms merged). The follow-up
`2026-10-04-orchestration-ideas-review.md:90` says it plainly: those numbers are from WHOLE tasks,
"a 622-word median, nemotron authors, an unrated xs reviewer. That is before stages and before
`3690fd8` (the fix that kept reviews from never approving a branch)". The post-fix baseline it
cites: 4 of 28 `changes` transitions then `ok`, 1 of 12 from round 2 on.

The current bounds are already there and are not the loop the 2026-10-03 data describes:
`REVIEW_ROUNDS_MAX=10` and `AUTO_FIX_ROUNDS_MAX=2` (`common/budgets.py`), `MAX_REJECTED=3`,
`MAX_HEIRS=3` (`common/parked.py`), plus the ladder's own end and the re-split bound. Cutting the
loop to one fix cycle on the strength of the stale numbers would very likely WORSEN results.
F3 should first measure the current reject->ok rate per round (per head, per lane, per rung -
`review_rounds_history` carries what is needed) and set the cap from that, or cap on "no NEW
finding" (`repeat_escalations` already counts repeats as failed rounds) instead of on the count.

### R3 (design rule for F1): the assessment is input, not the decider

The scout's route is rules-only by owner decision (2026-10-21: "no unclear route", the route is
the larger of the size and the complexity, both from data). The triage rules are what keep token
burn bounded (R1 above). The assessment document (schema 1.1) should therefore feed the EXISTING
evidence the rules already read - `complexity`/`complexity_why`, `files`, `check`, `assumptions` -
and/or order the candidate pool before triage, and the decision must still pass through
`scout.route()`/`triage()` unchanged. On any assessment failure (4xx/5xx, DEADLINE_EXCEEDED,
timeout, schema mismatch) the current path must stand exactly as it is: the scout's own standard
is "a policy file is never a reason to stop a dispatch", and that holds for the assessment too.
The assessment must never write a `lane:` itself - authors' lanes stand and only the
`routable()`-checked write path (scout/`before_room`) may set one.

### R4 (F1): the request must be a brief, not the task file

The door caps `task` at 8000 chars and the whole body at 16 KiB; the dispatcher reads task files
up to 200 000 chars (`picking.py` line 59). Build the brief from the front matter (acceptance,
check, files, complexity) plus a truncated body; never the raw file. Cache the answer per
(brief, base commit) the way the scout caches per (`text_sha`, base) - the rig already has the
fingerprint (`taskfile.brief_sig`) - so one assessment per task version, not per tick.

### R5 (F1): use `heuristic` mode in autodispatch

`heuristic` never calls a model (5 s server deadline, deterministic) and fits the tick budget
trivially. `auto` may call the classifier (30 s server deadline) and would consume the tick's one
planning call; it is also the mode the integration spec calls "too slow for autodispatch" (35 s).
A refused or timed-out assessment is treated as unavailable until the next tick (the scout's
`SPLIT_RETRY_H` backoff pattern), never retried in the same tick: the door queues nothing.

### R6 (F2/F4): there is no per-run state or ledger today, and the dispatcher's state file is not one

Today: the goal record (per room), the task files (git), the park store, and
`/var/lib/rig-autodispatch/state.json` - which is rewritten on EVERY pass, including refusals, and
holds no per-run usage. The fl-orchestrate features (durable run state, per-run usage/budget,
resume) have no counterpart. When they are added: a separate file per run (or per project+task
version), written with the existing `filestore.atomic_write`/`write_json` discipline, with bounded
retention (the `dispatched[-60:]` pattern). Do not move fields out of the goal record: the
handover and the panel read fixed field lists (e.g. `handover.py:1383`). Resource note: 109 is at
78% disk with swap nearly exhausted - an unbounded per-run ledger is a real risk there.

### R7 (F6): the measurement data exists; nothing has been written up

The live per-call evidence for the money bands is on the gateway:
`/var/lib/litellm/last-chance-refusals.jsonl` (holds BOTH `admitted` and `refused` lines, `kind`
field, the `room` a claim from spend-log metadata - the name is a misnomer; core
last_chance_gate.py:66-94), `usage.json` (per-alias spend rows, holds, cooldowns; the studio reads
it as version 2 at laneread.py:260 while the contract.md "Current" header still says v1, pushed to
109 every 15 min
by `litellm-usage-push`), and the planner's `p90`/`p95` per link (what `rung_timeout` already
consumes). `measurements/` has no last-chance/lead/paid bench - F6's job is to cut the report from
those logs, not to spend money on a new bench (free-first: reading the logs is free).

### R8 (acceptable, documented): degradation paths

`gateway.lane_served()` unreadable -> `served={}` -> the ladder runs on lane names only
(`rotate_worker` lines 510-519) - the same-model skip is lost, nothing else changes. The gateway
not listing `strong` -> `LEGACY_STRONG` (`reasoning`) stands in (`lanes.strong_rung`). The guard
`guard.json` unreadable -> `laneroles.FALLBACK` (pinned by test to the core's pools). All are
fail-toward-free and toward the old behaviour; none can route a first rung to money.

## 3. What each phase must not break

- **F1 (Assessment integration).** New `rigcore/assessment.py` + one call site before the scout in
  `dispatcher/scouting.py` (or in `pick_after_split`'s triage). Preconditions: R1 transport,
  R4 brief, R5 mode. Must stay untouched: `scout.route`, `triage`, `before_room`'s commit
  discipline, the one-model-call-per-tick rule (a heuristic assessment is not a model call; a call
  made through it must still count `called` if it ever becomes one).
- **F2 (durable run state / resume).** R6. New files beside the existing stores; the resume
  decision reads the SAME sources the ladder reads (`ladder_state`, `model_ladder`, parks) so a
  resumed run never re-takes a rung that was spent.
- **F3 (gates + handoff).** R2 first. "Short handoff" already exists in substance: `failure_text`
  (what the failed room left), `recut_note`/`burned` (carried into every new stage), the heir
  mechanism (`handover.py`) - the change is keeping them bounded and uniform, not adding a new
  handoff format.
- **F4 (per-run usage/budget).** The gateway already carries per-deployment spend, per-key caps
  and the last-chance daily ceiling; the studio already mirrors them (`usage.json`). The per-run
  ledger is a studio-side aggregation by the room's key alias - no second writer on the gateway
  stores (the "one door for each write" rule applies there too).
- **F5 (lane auto-react).** The planner (`model-plan --adapt`) is the only editor of the lanes,
  and it already reorders from measured `p90`/`p95` + rating; the studio already consumes the
  result (`rung_timeout`). The gap is reacting BETWEEN plan runs (sustained degradation, holds) -
  and that data already flows (`cooldowns.holds` in the snapshot). Keep the planner the sole
  editor: a studio tool that reacts records planner input and calls `request_plan`, it does not
  edit the lanes (core rule 3).
- **F6 (measurement of last-chance/lead/paid).** R7.

## 4. Verdict

No blocking regression was found in the current lane/model selection or orchestration logic: the
decision is single-owned, rules-first, fail-closed, and money is guarded in three independent
layers that block (and never ask a person) when the budget is spent. Two preconditions before
phase 1 (the R1 transport via `rig-api`, and the R4/R5 brief+mode discipline), and one before
phase 3 (re-measure the review loop per R2 before capping it). Everything else is compatible with
the plan as agreed.
