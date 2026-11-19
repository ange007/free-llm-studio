# Plan: fl-orchestrate-style managed orchestration for the rig rooms

Date: 2026-11-18. Status: agreed with the owner; the lane/model logic it builds on was
independently audited first
(`docs/research/2026-11-18-lane-and-orchestration-independent-audit.md`, findings R1-R8).
This file is a self-contained brief for a managed run (`/fl-run`) or a person: no prior
session context is needed.

## What we are building

The OpenCode plugin `fl-orchestrate` (core repo, `agent-tools/opencode/fl-orchestrate/`)
orchestrates work as: task assessment -> durable run state -> gated stages -> per-run
budget -> lane adaptation -> measurement. We port that idea to the rig rooms
(OpenHands) so that N tasks are taken in and progressed automatically.

Two deliberate differences from the plugin:

1. **No manual premium checkpoint.** Escalation to `last-chance` is automatic
   (the existing worker ladder) and budget-gated; an exhausted budget parks the run
   and never asks a person.
2. **Free-first.** Everything starts on free lanes; money is spent only by the ladder's
   existing last rung, which already exists and is guarded in three layers (audit §1).

## Repos and hosts

- **Workspace (all code changes land here):** the studio repo -
  `devtools-stacks/rig-core/rigcore/` (dispatcher, ladder, review, handover, records),
  `devtools-stacks/litellm/rig-api` (the gateway's narrow control surface, installed
  on 104), `devtools-stacks/host-scripts/rig-autodispatch` (+ `rig.conf`).
- **Read-only reference:** the core repo (free-llm) - `litellm/`
  (`task_assessment_http.py`, `lane_roles.py`, `last_chance.py`, `last_chance_gate.py`,
  `lead_lane.py`, `modelplan/`) and `docs/contract.md`. Nothing in the core repo is
  changed by this plan.
- **Live hosts:** gateway LXC 104 (LiteLLM :4000, rig-api :4010, assessment door on
  127.0.0.1:4100); studio LXC 109 (canvas, review-server, rig-autodispatch).
  109 has ~78% disk and swap nearly exhausted: no large test artifacts, fixtures
  cleaned up.

## Invariants (a phase FAILS if it breaks any of these)

- **I1.** A first rung is never paid / last-chance / lead (`ladder.routable`).
- **I2.** An exhausted budget parks, never asks (studio `lanes.last_chance_money` +
  the gateway's fail-closed `last_chance_gate`).
- **I3.** The scout's route stays rules-only. The assessment feeds the evidence the
  existing rules already read (complexity, files, check, assumptions) and/or orders the
  candidate pool before triage; the decision still passes through `scout.route()` /
  `triage()` unchanged. The assessment never writes a `lane:` (audit R3).
- **I4.** A planning tick makes at most ONE model call; the heuristic assessment makes
  none (the door's `heuristic` mode never calls a model; audit R5).
- **I5.** One writer per store: `config.yaml` / `providers.yaml` only through the
  gateway's `gateway_store`; lanes are edited only by `model-plan` (the studio records
  planner input via `write_policy` and calls `request_plan`); new files only through
  `filestore.atomic_write`.
- **I6.** Bounded retention for every new store (the `dispatched[-60:]` pattern).
- **I7.** Every fix carries the test that would have caught it: plain script, offline,
  own fixtures, never touches `/etc/litellm` or a live gateway (core rule 7; the
  studio's suite follows the same discipline).
- **I8.** A change to a published contract (usage.json, guard.json, the rig-api
  surface, the panel fields) is documented in the same commit: core
  `docs/contract.md` version bump where applicable, studio docs where applicable.
- **I9.** No private references in the tree (core: `tests/private-refs.sh`; studio:
  same discipline).
- **I10.** Every degradation path fails toward free and toward the old behaviour.
  Every new dependency is a knob that defaults to the old behaviour until accepted.

## F1 - Assessment integration (transport + client + one call site)

**Why.** The door exists on 104 (`task-assessment-http`: bearer fail-closed,
`heuristic` mode, 5 s server deadline, 16 KiB request / 128 KiB answer bounds,
`task` capped at 8000 chars, max 4 in-flight, stable error codes) - but 109 cannot
reach it (audit R1): it binds `127.0.0.1:4100`, and 109's only paths to the gateway
are `LITELLM_URL` :4000 and `rig-api` :4010.

**Work.**

1. `devtools-stacks/litellm/rig-api` (installed on 104): one new narrow route
   `POST /task-assessment`, added as an inline route branch in `do_POST` the
   way `POST /spend-window` is (rig-api:313), delegating to a module function.
   (`COMMANDS` at rig-api:122 is the sign-in command table, NOT a route table -
   do not add it there.) Same rig-api token auth as the other routes (missing
   or wrong token -> 401, as today, rig-api:309). It forwards the body to the
   door (`http://127.0.0.1:4100/v1/task-assessment`, host:port overridable from
   `/etc/rig.conf` like the other rig values) with the assessment bearer read
   from the gateway's own `/etc/litellm/assessment-token` - the token never
   leaves 104. **Body bound:** the global `MAX_BODY = 2048` (rig-api:135, 298-299)
   would reject every real brief (the door allows 16 KiB), so this route uses
   its own cap of the door's 16 KiB, still checked BEFORE the body is read, with
   a test pinning it. The door's stable error codes pass through unmapped; a
   bounded client timeout shorter than the unit's; door down ->
   `503 ASSESSMENT_UNAVAILABLE` (it must never hold the caller).
2. `rigcore/assessment.py` (new, stdlib only): the client and the brief builder.
   The brief = front matter (acceptance, check, files, complexity) + truncated
   body, capped at 8000 chars / 16 KiB (audit R4) - never the raw task file
   (the dispatcher reads task files up to 200 000 chars). Mode is `heuristic`
   only (audit R5). The answer is cached per (`taskfile.brief_sig`, base commit)
   - one assessment per task version, not per tick. A failed call
   (4xx/5xx, `DEADLINE_EXCEEDED`, timeout, schema mismatch) marks the door
   unavailable for that task until the next tick + backoff
   (`AUTODISPATCH_ASSESS_RETRY_H`, the `SPLIT_RETRY_H` pattern); it is never
   retried inside the same tick (the door queues nothing).
3. One call site in `dispatcher/scouting.py`, before the scout's model step.
   The assessment's stages/risk/complexity feed the evidence of I3; the route
   and triage run unchanged after it.
4. Knobs: `AUTODISPATCH_ASSESS` (default `off` - flipped to `on` only after
   acceptance), `AUTODISPATCH_ASSESS_URL` (default: the rig-api address + path
   from `rig.conf`), `AUTODISPATCH_ASSESS_RETRY_H`.

**Acceptance (all pass before F2 starts).**

- Unit tests (offline, mocked door): auth; byte bounds; every stable error code
  passed through; brief size caps; cache (same brief_sig -> exactly one call);
  unavailable-backoff (no second attempt in the same tick).
- The rig-api route tested against a temporary door: no/wrong token -> 401 and
  the door is not called; with the token -> forwarded; door down -> 503.
- The route's own 16 KiB body cap is pinned by a test (a 2049-byte body is
  refused at the rig-api, a body up to 16 KiB is forwarded) so the global
  `MAX_BODY=2048` cannot silently truncate real briefs.
- The tick budget holds: a dry pass with the assessment ON adds no model call
  and completes within `TICK_BUDGET_S` (measured before/after, recorded).
- Deployed to 104 + 109 through the existing stack procedure; live check from
  109 with the rig-api token succeeds, without it fails.
- I8 note for the new rig-api route. The core `contract.md` is NOT changed
  (the door is untouched).

## F2 - Durable run state and resume

**Why.** fl-orchestrate keeps run state across restarts. Today the rig has the
per-room goal record, the task files in git, and the parks - but no per-run
record, and `/var/lib/rig-autodispatch/state.json` is rewritten on every pass
and carries no per-run facts (audit R6).

**Work.**

1. `rigcore/common/runstate.py` (new) + one file per run (key: project + task
   version, or an explicit run id): the plan (stages, planned lanes), the
   rungs spent so far, the resume point, the status (running / parked / done /
   aborted), the usage pointer (F4 fills it), and **per-stage result/errors**
   so a resumed run can produce the resume report (the fl-orchestrate
   reference keeps `status`/`result`/`errors` per stage). Written with
   `filestore.atomic_write` under the existing per-goal lock discipline;
   retention bounded (last N per project, the `dispatched[-60:]` pattern of
   rig-autodispatch:713-715; I6).
2. The resume path: on autodispatch start and on a room restart, read the run
   record AND the same sources the ladder reads (`ladder_state`,
   `model_ladder`, parks; these are real goal-record fields - lanes.py:467,
   :481, :535, :541, handover.py:766). A resumed run never re-takes a spent
   rung and never re-dispatches a stage already committed - the git commit is
   the fact.
3. `rig-autodispatch` persists the run record at exactly the points where it
   already commits task files (one commit per decision stays the rule).

**Acceptance.**

- Tests: a killed pass resumes at the same rung (fixture run record + ladder
  state); a corrupted / partially written state file leaves the last valid
  version (atomic_write property); an already-committed stage is not
  re-dispatched; a park is respected on resume.
- Live dry check: restart `rig-autodispatch` mid-run in dry mode; the before/
  after state dump matches the records.

## F3 - Gates and handoff hardening

**Precondition (audit R2) - measure before capping.** The "66% reject, the loop
does not converge" gap comes from the 2026-10-03 review, which is pre-stages and
pre-`3690fd8`; the cited post-fix baseline is 4/28 `changes`->`ok`, 1/12 from
round 2 on. The data to decide with already exists: `review_rounds_history`
(see `gate/check.py`). Step 1 below is a data cut with NO behaviour change;
the cap decision comes from those numbers, not from the stale ones.

**Work.**

1. Measurement report (data pull): reject->ok per round, per head, per lane,
   per rung, from the existing goal records. Decision note: keep
   `AUTO_FIX_ROUNDS_MAX` at 2, lower it, or cap on "no NEW finding"
   (`repeat_escalations` already counts repeats as failed rounds) instead of on
   the count.
2. A uniform bounded handoff. The handoff fields already exist and are produced
   in several places, not one: `roomplan.failure_text` (roomplan.py:75, already
   size-capped `limit=1800`), `split.recut_note` (picking.py:242, 282),
   `burned` (travels as a parameter into every new stage brief, picking.py:167,
   283; `handover._end_burned` lanes.py:452, 634), and the heir note
   (handover.py). Keep these the single set of handoff fields, all size-capped,
   on every `end_ladder` / recut / heir transition. The fixed field list a
   change must not break is handover.py:1383 (incl. `review_rounds_history`,
   `repeat_escalations`) - a test pins it.
3. A cap (only if step 1 justifies it): a config knob whose default is the
   current value, changed only with the measurement attached.

**Acceptance.** The report with real numbers lands in `docs/research/`; a test
that every `end_ladder` transition produces the same handoff fields within the
caps; if a cap changes, a test pinning old value -> new default.

## F4 - Per-run usage and budget

**Work.**

1. The per-run ledger lives in the run record (F2): attributed by the room's
   key alias from the gateway's spend log (per-request lines, each carrying the
   room's key), read through the existing narrow spend read
   (`rig-api` `POST /spend-window` / `spend_window.serve`). Step 1 of F4 is
   verifying the exact column name in the spend log; if it is absent, the
   ledger falls back to per-lane (alias) attribution from the mirrored
   `usage.json` rows and the budget check sums the lanes the run's rooms used.
   `usage.json` (rows grouped per model alias, contract.md section 2) stays
   the source of totals, purse, cooldowns and holds; it has no per-key field, so
   it is not the attribution source. No second writer on any gateway store (I5).
2. A per-run budget knob (USD; default: unset = unbounded = today's
   behaviour). Over budget -> the run parks with the reason (I2); the ladder
   is untouched.
3. The per-run usage summary appears on the park / done card.

**Acceptance.** A test that the ledger total equals the spend-log lines of the
run's key (fixture spend log); a test that an over-budget run parks and makes
no paid call (simulated snapshot); the live check is read-only. I8 note:
`usage.json` is read by the studio as version 2 (laneread.py:260) while the
contract.md "Current" header still says version 1 - the note records that the
header is stale (no contract change needed for F4 itself).

## F5 - Lane auto-react between plan runs

**Why.** `model-plan --adapt` reorders lanes from measured p90/p95 + rating, but
only when a plan runs. Sustained degradation in between is visible in the
snapshot (`cooldowns.holds`) and currently unacted.

**Work.**

1. A detector as one step of the autodispatch tick (109), rules-only, knob
   `AUTODISPATCH_LANE_REACT` default `off` (I10): it reads the carried snapshot
   (`usage.json` `cooldowns.holds`, version + age checks as `laneread.budget_ok`
   has them) and tracks, in the autodispatch state, the first-seen epoch of
   each held (alias, model) signature. The same-served-model repeat IS the
   signature persisting: the model is served on a lane and the gateway keeps
   holding its deployments (the row reappears after each cooldown). Sustained
   = the same signature observed across N plan intervals (default N=2,
   interval 30 min - the model-policy cadence), and a re-ask cooldown (default
   6 h) keeps it from firing every tick. On fire it writes one ask document
   (`plan-ask.json`: version, stable id = hash of the signature set and the
   re-ask moment (a new ask, a cooldown later, is a new id), written, the hold rows as evidence) to the panel state
   directory. In `dry` (its own knob, or a dry tick) it says what it sees held and writes nothing.
2. The channel 109 -> 104 is the existing reverse leg of `litellm-usage-push`
   (hypervisor, 15 min; it already carries `model-outcomes.json`,
   `room-window.json`, `route-verdicts.json` into `/etc/litellm/` with JSON
   validation and a `.new` + `mv` rename). `plan-ask.json` rides the same loop.
   The gateway never reaches out; it is pulled from.
3. On the gateway (104) a studio-installed watcher (`rig/lane-plan-ask-gateway.py`,
   the `*-gateway.py` installer pattern): tool `/usr/local/bin/lane-plan-ask`
   plus a 10-min timer. For an ask with a fresh `written` (default under 4 h)
   and an id it has not seen (state via `gateway_store.update_json`, capped),
   it calls `gateway_store.request_plan()` - the one door for a plan run
   (core `litellm/gateway_store.py` :1165). The planner's own lock
   (`/run/model-plan.lock`) makes the fire-and-forget safe: a second
   `model-plan` takes it non-blocking and exits 0 at once ("stopping rather
   than racing it", core `modelplan/write.py`), so a concurrent plan costs
   one recorded no-op, never a double plan.
4. The studio never edits lanes itself (I5); it keeps consuming the planner's
   output exactly as today (`rung_timeout`, `laneroles`); no new consumer.

**Design notes (measured in the core, read-only, 2026-11-18).**

* Plan cadence today: `model-policy` wakes every 5 min (OnUnitActiveSec=5min)
  and its eight stages ask plan runs on their own periods (quota-watch /
  quota-replan 5 min, refusals 10 min, ...), `measured-rating` asks hourly
  when it wrote a rating, `model-autoroute` weekly. NONE of those eight
  stages sees the 429 cooldowns: those holds live in the proxy's memory
  (`quota_gate` publishes them to `usage.json` only), and the stages read
  quota files and refusal logs - so a sustained hold generates no plan ask
  at all. That is the gap this phase fills.
* There is NO plan-ask/flag file in the core: `plan_requested` is
  memory-only, and nothing besides the core's own callers reaches
  `request_plan`.
* The spec's `write_policy` leg is replaced by the ask file, deliberately.
  `model-plan` reads from `providers.yaml` only the action sections (deny /
  pin_head / paused / unpin) - there is no free-form note path it parses, and
  writing an action on the studio's own judgment would be a lane decision the
  planner alone makes (I5). The reaction does not need a note: the triggered
  run replays the spend log fresh (`spend_window.copy_select_sql`), so the
  429s and holds of the last minutes are its own evidence - exactly what the
  run that started an hour before could not see. The ask file is the recorded
  planner input: who asked, when, on which evidence.
* The 15-min carry latency is inside the signal's own age (a sustained hold
  is at least 2 plan intervals old when it fires); the value is the re-plan
  pulled forward from the next scheduled ask, not the carry speed.

**Acceptance.** A test with simulated sustained holds: the ask document is
written (planner input recorded), the watcher calls `request_plan` once for a
new id, lanes untouched by the studio side (the tool writes no lane file and
no `providers.yaml`); a test that a single hold does NOT trigger it (no
flapping); a test that a fired signature re-asks no sooner than the cooldown;
a test that a hold that left and came back is not sustained from its first
new sighting. The watcher: a repeat run with the same id kicks no second
plan; a stale ask (past validity) kicks none.

## F6 - Measurement of the money bands (last-chance / lead / paid)

**Work.**

1. A report generator (studio; offline over fixture copies) cutting a report
   from the data that already exists on the gateway:
   `/var/lib/litellm/last-chance-refusals.jsonl` - note the file holds BOTH
   `admitted` and `refused` lines (`kind` field; the name is a misnomer;
   `room` is the caller's claim from spend-log metadata, "a claim, not an
   identity" - core last_chance_gate.py:66-94), so the generator filters by
   `kind` and states room attribution as a claim; `usage.json` (per-alias spend
   rows, holds, cooldowns), and the planner's per-link p90/p95.
2. The live run: a report under `measurements/`. No new paid bench - free-first,
   reading logs is free (audit R7).
3. A summary in `docs/research/`: per-rung usage, spend, admit/refuse rates,
   latency vs the free lanes.

**Acceptance.** The generator is offline and fixture-tested; the live numbers
agree with the panel's spend page (spot check).

## Phase gates and order

F1 -> F2 -> F3 -> F4 -> F5 -> F6, strictly in order. A phase passes when: the
repo's test suites are green (core: `for t in tests/*.py; do python3 "$t" ||
echo FAILED: $t; done`, `bash tests/smoke-install.sh`,
`bash tests/private-refs.sh`; studio: its rig-core suite as the repo
documents), the acceptance list is MEASURED not assumed, the deployment is
dry-verified, and the commit carries the I8 note. Each phase commit names its
rollback (a revert of the commit; the knob's default restores the old behaviour)
and new artifacts on 109 total under 50 MiB. A failed acceptance stops the run:
the report says what failed, and no later phase starts.

## Out of scope (explicit)

- No manual premium checkpoint; no new paid lane; no panel UI.
- No changes to the assessment door itself on 104 (F1 only reaches it).
- No new listening ports on 104 (only a route inside the existing rig-api).
- No changes to the core repo; `/etc/rig.conf` stays the only home of
  rig-specific values.
