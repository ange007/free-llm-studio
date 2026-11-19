---
id: rig-state-2026-10-22-the-error-readers-the-one-table-did-not-reach
severity: critical
priority: P0
project: free-llm-studio
source: audit
estimate_h: 3
depends_on: []
evidence:
  - "Audit F8 step 1-3 landed 2026-10-22: `scrub.fail_kind` is the code table, `infraend.infra_error` the one decision (breaker, resume, credit, digest, ladder), `scrub.hit_step_limit` the one step-limit reading; tests/test_one_infra_vocabulary_2026_10_22.py holds a corpus of 26 real texts through every reader."
  - "Left on purpose, each a different decision on text that is not only a room's last error event: `rigcore/supervise/stall.py:603-620` (`QUOTA_MARKS`, `LONG_MARKS`, `SHAPE_MARKS`, `CONNECTION_MARKS`: which RECOVERY to try on a stalled room - another model, condense, rewrite, resume - on arbitrary agent text, with a status-code regex that refuses a bare '503' because it matches 'line 503'); `rigcore/audit/canvasapi.py:202` `LANE_MISSING_MARKS` (the router is short of a lane, copied from bridge.py); `rigcore/review/spent.py` / `common/ladder.py` read the step limit through `room.max_steps_stop`, already folded."
  - "Still literals: `devtools-stacks/review-panel/panel.js:277` and `pages/dash.html:1099` compare `fail_code === 'MaxIterationsReached'` where the same rows already carry `fail_kind: 'max_steps'`; `infra_fault.SPENT_RE`/`WAIT_RE` (a spent allowance against a per-minute wait) copy the rule of the core's `quota_gate.learn_balance` (separate repository)."
acceptance: "(1) `stall.py` asks `scrub.fail_kind` for the kind it already names (`quota`/`rate_limit` -> change model, `provider_down` -> resume, `bad_request` with a context shape -> condense) and keeps only what the kinds cannot say (`LONG_MARKS`, `SHAPE_MARKS`, the bare-status guard), with a corpus test like tests/test_one_infra_vocabulary_2026_10_22.py; (2) the panel's JS reads `fail_kind === 'max_steps'` (tier 3 `--tier3` on the room pages is green); (3) `LANE_MISSING_MARKS` becomes a reading of the `model` kind plus the 'no healthy deployments' text, or is documented as the one place that keeps it and why; (4) the spent-vs-wait refinement of `infra_fault.lane_fault` is either one function in `scrub` or a pointer to the core's rule."
generated_by: the agent that folded F8
proposed_on: 2026-10-22
---

# The error readers the one table did not reach

The audit's F8 asked one owner for "was a room's end an infra fault". It has one now (`rigcore.common.infraend.infra_error` over `scrub.fail_kind`), and the step limit has one
(`scrub.hit_step_limit`). Three readers of the same kind of text still carry their own markers; they answer a different question (what to do next, not whether it was infra), so they were
not folded blind. This task decides each: fold onto the kinds, or keep with the reason written down.

Do it after the F8 ship has been live a few days, so the corpus can be extended with the real texts the new table meets (`room-failures` digests and the `infra_excluded` count in
`model-outcomes` show them).

## Outcome (2026-11-10)

(1) `supervise.stall.recovery_for(detail, gone)` asks `scrub.fail_kind`: quota/rate_limit -> another model, provider_down/timeout -> resume;
it keeps only `SWITCH_MARKS` ("resource exhausted", the router's "no deployments available" cooldown), `LONG_MARKS`, `SHAPE_MARKS` and the
bare-status guard; `QUOTA_MARKS`/`CONNECTION_MARKS` are gone. Corpus `RECOVERY` in `tests/test_one_infra_vocabulary_2026_10_22.py`
(17 texts). One behaviour change: a plain "Request timed out" now resumes (a transient infra kind) where it fell through before.
`remote end closed` joined `provider_down` in the one table. (2) `panel.js` `taskStatus` and `dash.html` read `fail_kind === "max_steps"`;
`taskrows`, `taskdetail` and `dash_tables` rows carry `fail_kind`. (3) `LANE_MISSING_MARKS` lives once in `scrub` (`scrub.says_lane_missing`);
`gateway` and `audit.canvasapi` alias it. (4) `scrub.allowance_spent` (`SPENT` without `WAIT`) is the one function; `infra_fault.lane_fault`
calls it, with a pointer to the core's `quota_gate.learn_balance`. Ratchet: `test_no_reader_keeps_a_vocabulary_the_table_already_has`.
