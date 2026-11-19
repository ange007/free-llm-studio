# Independent review of PLAN-fl-orchestrate-integration (2026-11-18)

Scope: the plan `docs/plans/PLAN-fl-orchestrate-integration.md` and the audit it builds on
(`docs/research/2026-11-18-lane-and-orchestration-independent-audit.md`), checked against the
studio repo (`devtools-stacks/`) and the core repo (`free-llm/litellm/`). Two independent
reviewers ran without session context (subagents, fl-reviewer); their verified state was
carried forward and the remaining UNVERIFIED items were resolved by direct code checks in the
coordinator session. No host was modified; only this report file was written.

## Verdict

**approve-with-changes.** The plan's factual base is solid: every studio mechanism it relies on
(tick budget, one-model-call rule, ladder invariants, the fail-closed gates, the handoff fields,
the planner-input API, the 15-min usage push) was verified true with file:line evidence. The
changes required are: three concrete fixes to F1 (as written it is unimplementable in two ways
and has one wrong acceptance value), one mechanism fix to F4 (attribution source), two wording
fixes to F3/F5/F6, and two process additions to the phase gates. None of these changes the
plan's design (I1-I10, the phase order, measure-before-cap, planner-as-sole-editor).

## Findings

| # | Sev | Status | Phase | Finding |
|---|-----|--------|-------|---------|
| 1 | major | confirmed | F1 | "added to `COMMANDS` in the existing style" names the wrong construct. `COMMANDS` (rig-api:122) is a dict of sign-in dispatch commands, not a route table. The existing narrow-route style is an inline `if route == "/spend-window"` branch in `do_POST` (rig-api:313-315) delegating to a module function. Fix: F1.1 reworded. |
| 2 | major | confirmed | F1 | Acceptance "no token -> 403" is wrong: rig-api answers **401** for missing/wrong `X-Rig-Api-Token` (rig-api:54, 308-309, `hmac.compare_digest`). Fix: acceptance reworded to 401. |
| 3 | major | confirmed | F1 | rig-api caps ALL POST bodies at `MAX_BODY = 2048` (rig-api:135, 298-299), checked before the read; the assessment door allows 16 KiB. Without a route-specific cap, every real brief is rejected at 2048 bytes and F1 is a no-op. Fix: F1.1 now requires a route-specific bound override (before-read check kept) plus a pinning test. |
| 4 | major | confirmed (premise holds, wording fixed) | F6 | `/var/lib/litellm/last-chance-refusals.jsonl` holds **both** `admitted` and `refused` lines - `last_chance_gate._record` (core litellm/last_chance_gate.py:66-74) writes `{"kind": "admitted"\|"refused", "alias", "model", "room", "why"?}`; admitted at :91, refused at :93. The file name is a misnomer. The `room` field is the caller's claim from `spend_logs_metadata` ("a claim, not an identity", :57-63). Fix: the F6 generator must filter by `kind` and state room attribution as a claim. |
| 5 | major | confirmed (mechanism gap) | F4 | `usage.json` spend rows are grouped **per model alias, not per key**: contract.md section 2 - `rows[]: alias, served, calls, failed, avg_s, tok_in, tok_out, spend`. There is no per-key (room) field, so "attribute the mirrored usage.json to the run's room key alias" is not buildable as written. Fix: F4.1 now attributes per-request spend from the gateway's spend log (room key alias per request; verify the exact column as F4 step 1), with per-lane (alias-row) attribution from usage.json as the fallback; usage.json stays the source of totals/purse/cooldowns. Note also: the studio reads usage snapshot **version 2** (laneread.py:260-262) while contract.md's "Current" line says version 1 - the contract header is stale on this point and the I8 note for F4 should say so. |
| 6 | major | confirmed (mechanism exists, name fixed) | F5 | `write_policy` / `request_plan` exist in core **`gateway_store.py`** (`def write_policy` :880, `def request_plan` :1165; the rule's own docstring at :23-24), not in `litellm/modelplan/`. F5's "the studio never edits lanes itself" mechanism is sound. Fix: F5.1 now names `gateway_store.write_policy` / `gateway_store.request_plan`. |
| 7 | minor | confirmed | F3 | The handoff fields are not all in handover.py: `failure_text` is `roomplan.failure_text` (roomplan.py:75, size-capped `limit=1800`), `recut_note` is `split.recut_note` (picking.py:242, 282), `burned` travels as a parameter into every new stage brief (picking.py:167, 283; lanes.py:452, 634 cite `handover._end_burned`), and the fixed field list a change must not break is at handover.py:1383 (incl. `review_rounds_history`, `repeat_escalations`). Fix: F3.2 now names the actual producers; "one code path (handover.py)" removed. |
| 8 | minor | confirmed | audit | Line drift in the audit doc: `pick_lane`=372 / `next_step`=519 (ladder.py), not "453-504"; `budget_ok` is at laneread.py:241, not picking.py; the handover field list is handover.py:1383, not 1382. Audit doc corrected. |
| 9 | minor | resolved (no plan change) | F2 | The resume sources `ladder_state` / `model_ladder` are real goal-record fields: lanes.py:467 ("land in the goal record as `model_ladder`, `model_failures`, `model_switches` and `ladder_state`"), :481, :535, :541; read back at handover.py:766. The `dispatched[-60:]` retention pattern is real: rig-autodispatch:713-715. |
| 10 | minor | gap (process) | gates | No named rollback step for the F1 deploy (104) or any phase; 109's constraint (~78% disk, swap nearly exhausted) is stated in "Repos and hosts" but never made a gate condition. Fix: phase gates now require a named rollback per phase (the knob default restores the old behaviour) and bound new artifacts on 109. |
| 11 | minor | gap (reference) | F2/F4 | The fl-orchestrate reference keeps per-stage `status`/`result`/`errors` in its durable run store (tests/test-run-store.js:18, test-durable-runner.js:94) and bounds the per-run budget as a **paid-dispatch count** (`maxPaidDispatches`, runner.js:1046, 1120) - a client-side count, cheaper than USD attribution. The plan's F2 run record should keep per-stage result/errors for the resume report; its F4 USD budget is the rig's natural unit and stands, with finding 5's attribution fix. |

## Verified-true evidence (carried from the two review sessions + coordinator checks)

| Claim | Evidence |
|---|---|
| Assessment door contract | core litellm/task_assessment_http.py: bounds 16 KiB/128 KiB (:66-67, checked before the body read :352-358); `task` cap 8000 (:62); max 4 in-flight, no queue, 429 (:70, :261-262); server deadlines heuristic 5 s / auto 30 s (:68-69); stable error codes (:75-83); default bind 127.0.0.1:4100 via `ASSESSMENT_HOST`/`ASSESSMENT_PORT` (:441-442); bearer fail-closed - 503 no token / 401 no Bearer / 403 wrong, engine never called after a refusal (:242-254); token file default `/etc/litellm/assessment-token` (:96-99) |
| I1: a first rung is never money | ladder.py: `routable` :124; `_NEVER_ROUTED = (PAID_LANE, LAST_CHANCE_LANE, "lead")` :121; `money_rung` :106; `end_rung` :113; `build_ladder` :200; `FAILED_ROUNDS_PER_SWITCH=1` :57; `MODEL_FAIL_LIMIT=1` :58; `CUT_DEPTH_MAX=2` :77; `deployment_class` :161; `lane_is_free` :192; `same_served_model` :336 |
| I2: money guarded, exhaustion parks | lanes.py: `last_chance_money` :418; `strong_rung` :388; `rotate_worker` :457; `end_ladder` :590; core last_chance_gate fail-closed 403 + journal |
| Scout route rules + one model call per tick | scout.py: `work_size` :439, `work_route_of` :484, `route` :521, `triage` :582; scouting.py: tick budget docs :21-68, `called` flag into `before_room` :171 and `scout_step` :288 ("must wait for the tick's one model call"); `SPLIT_RETRY_H` backoff at :196/:314/:412; knob `AUTODISPATCH_SPLIT_RETRY_H` default 6 h (knobs.py:39); `TICK_BUDGET_S` from unit `TimeoutStartSec` minus margin (knobs.py:247, rig-autodispatch:213) |
| Dispatch gate | picking.py: 200 000-char task read :59 (also :270); `pick_with_lane_gate` :373 with `LANE_GATE_TRIES=4` loop :382 (knobs.py:82); `budget_ok` at laneread.py:241 with the version-2 check :260-262, `cooldowns.holds` fail-closed :282-285 |
| State discipline | records.py: `goal_lock` per-record flock shared across processes :510-519, `save_goal` :771, `recall_goal` :1016, atomic write under the lock :598-606; `filestore.atomic_write` common/filestore.py:32; `state["dispatched"] = state["dispatched"][-60:]` rig-autodispatch:715; `state.json` rewritten on every pass (write_state at :227/:254/:261/:273/:293/:309/:316/:329/:370/:377) |
| F3 data and caps | budgets.py: `AUTO_FIX_ROUNDS_MAX=2` :22, `REVIEW_ROUNDS_MAX=10` :23, `MAX_REJECTED=3` :17, `MAX_HEIRS=3` :19; gate/check.py:502 reads `review_rounds_history`; `repeat_escalations` counted as failed rounds (lanes.py:492 `failed_with_repeats`; review/landing.py:338; handover.py:754; fixround.py:240); fingerprint `taskfile.brief_sig` common/taskfile.py:489 |
| F4 transport | `litellm-usage-push` every 15 min (systemd/litellm-usage-push.timer `OnUnitActiveSec=15min`; rig-notify:44; lanes.py:39); usage.json shape contract.md section 2 (per-alias rows); spend log narrow read exists as rig-api `POST /spend-window` (rig-api:59, 313-315) over `spend_window.serve` |
| F5 mechanism | core gateway_store.py: `write_policy` :880, `request_plan` :1165, the rule's docstring :23-24; the studio already consumes planner output - `rung_timeout` ladder.py:581-590 reads the planner's `model_info.adapt` p90/p95 (gateway.py:72-82, "today `model-plan --adapt` writes only `p90`") |
| F6 data | last_chance_gate.py:66-94 (both kinds, room claim); usage.json `last_chance.queue` / `lead.queue` (contract.md:205); planner p90/p95 per link (ladder.py:584-590) |
| Phase-gate citations | core tests exist: `tests/private-refs.sh`, `tests/smoke-install.sh`; AGENTS.md checks block matches the plan's gate commands |

## What was changed in the plan (all applied)

- F1.1: inline route branch (not `COMMANDS`); route-specific 16 KiB body cap over the global
  2048, checked before the read, with a pinning test.
- F1 acceptance: 401, not 403.
- F3.2: actual handoff producers named; the 1383 field list is the one that must not change.
- F4.1: attribution from the spend log (room key alias per request; column verified as F4
  step 1), per-lane fallback; usage.json demoted to totals/purse/cooldowns; note that the
  contract.md version header is stale (studio reads v2).
- F5.1: `gateway_store.write_policy` / `gateway_store.request_plan` named.
- F6.1: filter by `kind`; room stated as a claim.
- F2: per-stage result/errors kept in the run record (reference behaviour); evidence for the
  resume sources added.
- Phase gates: named rollback per phase; 109 artifact bound.
