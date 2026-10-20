---
id: rig-bridge-2026-09-28-review-that-converges
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-09-28: can each review round go to a different model when one does not cope; can small
    models help; do reviewers need tool calling? 'Давай продумаємо та реалізуємо.'"
  - "pie-js-12 (room d7f3fbf3): 446/446 tests green, and the reviewer's only findings were two MINORS
    (PROJECT-MAP.md timestamp, partly ticked task checkboxes), yet its verdict was `changes`, four rounds,
    two automatic fix rounds spent. The merge rule already says 'no finding above minor' - the model's own
    verdict word overrode the rule's intent."
  - "kontrl-tariff-34 (room 3e0b594c): 9 review rounds, auto_fix_rounds 2, run red: 2 failed of 434, both
    in the room's OWN new test TariffBenefitsTest (a makeAdmin() helper not assigning the API-guard role; a
    test expecting German translations absent from its fixtures). The implementer cannot fix its own test
    on its lane; a different reviewer would not change that."
  - "vicus-prod-47 (room 479478ed): the reviewer said `ok` while the branch deleted composer.lock,
    _ide_helper.php and .phpstorm.meta.php (43,562 lines) - caught only by the deterministic hygiene gate
    (04ee8c0 (archive: «feat: every room ending runs a deterministic hygiene check on its…»))."
  - "Reviewers today are agent rooms on one lane (`review`) with tools; no model rotation, no arbiter, and
    the verdict is whatever word the model returns."
acceptance: "(1) the verdict is derived from the findings by rule - ok when no finding is above minor, changes
  otherwise, with the model's own word kept only as a note; (2) each review round of a task runs on a
  different model than the previous round and than the implementer, drawn from a reviewer pool, with the
  model recorded per round; (3) a static reviewer - one chat completion over a pre-assembled bundle (task,
  acceptance, diff, full touched files within a cap, test result and failure excerpt, hygiene list),
  answering JSON {verdict, findings[{severity, where, what}]} validated against a schema - runs first and
  can use models without tool calling; the agent reviewer runs only when the static one asks for more
  context or the bundle exceeds the cap; (4) after two rounds whose findings the room claims fixed but the
  reviewer repeats, an arbiter (a strong model with a small daily allowance) judges the disputed findings
  once, and its ruling is binding for that round; (5) when automatic fix rounds are spent with a red run,
  one fix round runs on a stronger implementer lane before the task goes to a person; (6) proven live on
  pie-js-12 (minor-only -> ok) and kontrl-tariff-34 (escalated round), and by tests for each rule."
generated_by: owner
proposed_on: 2026-09-28
---

# Review that converges

## Why reviews loop today
Three separate causes, each measured:
- **the verdict word:** a minor-only review said `changes` (pie-js-12);
- **the implementer:** it could not fix its own test, and more review rounds did not help (kontrl-tariff-34);
- **what the reviewer misses:** a 43k-line deletion was waved through, and only hygiene caught it (vicus-prod-47).

## Design
1. **Verdict by rule.** `review_verdict` = `ok` iff every finding is minor or below. The model's word is
   stored as `review_verdict_model` for the card.
2. **Reviewer rotation.** A reviewer pool of models from different families: the `review` lane's
   deployments plus large-context free models. Round N picks the best-scored model that
   - was not used in the task's earlier rounds,
   - and is not the implementer's model family.

   It is recorded per round. The gateway gets a `review-static` lane with no tool-calling requirement, so
   models without tools qualify, and an `arbiter` lane built from high-quality, low-daily-allowance
   models, so the allowance counter keeps it honest.
3. **Static reviewer first.** The bridge assembles the bundle, capped, for example at 60k tokens: diff
   plus touched files, trimmed around the hunks when larger. It is ONE completion on `review-static` with a
   JSON schema, and the result is validated. If the model returns `need_more: [paths]`, it gets one second
   pass with those files. If it cannot decide, or the bundle is over the cap, the existing agent reviewer
   runs.
4. **Arbiter for disputes.** A finding repeated in two consecutive rounds, which the room's closing note
   claims to have fixed, goes to `arbiter` with the bundle and both rounds. The ruling upholds or
   dismisses each disputed finding. Dismissed findings do not count toward the verdict.
5. **Escalation for the implementer.** auto_fix_rounds spent AND run red means one more fix round with
   the room's profile switched to a stronger lane, `reasoning` or `plan-paid` if its budget allows,
   verified by `switch_and_verify`. Then it goes to a person.
6. **Small-context models:** later, on the `helper` lane
   (rig-model-2026-09-27-observation-and-test-log-compressors-have-no-lane-to-run-on). They give per-file
   checks of the diff against the acceptance, and a failure digest for the static reviewer's bundle. Not
   in this task.

## Out of scope
Changing the hygiene gate. It already catches deletions and junk deterministically, and it stays the
first line.

## Outcome (2026-09-28)

All five design items landed in `devtools-stacks/oh-telegram/bridge.py` (item 1 also mirrored in
`goal-watch.py`'s own duplicate verdict block - see below), installed live on 109, and proven against
copies of the real records named in the acceptance line.

**(1) Verdict by rule.** `verdict_by_rule(verdict, findings)`: `ok` iff no finding is above minor;
`no_verdict`/`diagnosis` and an empty-findings `changes` pass through unchanged, exactly as asked.
`collect_reviewer_verdicts()` and the new shared `land_review_round()` (below) both derive
`review_verdict`/`review_ok` through it and keep the model's own word in `review_verdict_model`; the
merge gate, `auto_fix_round()` and auto-merge still read `review_verdict`/`review_ok` unchanged.
`goal-watch.py` runs a second, independent copy of the verdict-landing logic inline (not a call into
`collect_reviewer_verdicts()`) - patched separately, one line, to call the same `verdict_by_rule`.
**Live replay:** d7f3fbf3 (pie-js-12)'s own stored record - model verdict `changes`, two `minor`
findings - `verdict_by_rule` on the real data returns `ok`.

**(2) Rotation.** `review_models` on the task record, appended once per landed round.
`next_review_lane(prow, implementer_family, pool=REVIEW_CAPABLE_LANES)` picks the earliest lane in
`("review-static", "review", "reasoning")` not already in `review_models` and not the implementer's
model family (`model_family()`, read off `litellm_tiers()`); relaxes the family rule before repeating
a lane. **Granularity actually achieved: the lane, not an individual model.** `switch_profile`/
`switch_and_verify` can only ever hand a room *a lane name* - LiteLLM's own router picks the live
deployment inside that lane per request - so "a different model" in the acceptance sentence is met at
the lane level: round N gets a lane whose current model differs in family from the implementer's and
from every lane this task has already used, never a specific deployment chosen underneath one.

**(3) Static reviewer first.** `build_review_bundle()` assembles task file + diff + touched files
(capped ~60k tokens, `STATIC_REVIEW_TOKEN_CAP`; the required part - task/diff/test/hygiene/preview -
is never trimmed, only the touched-files section shrinks to fit) + `test_line`/`test_fail_excerpt` +
hygiene + the preview build error. `run_static_review()` sends it as ONE chat completion to lane
`review-static` through the gateway on the bridge's own key (`gateway_chat_completion`, the same
direct-call shape `transcribe()` already used), validates the JSON `{verdict, findings[{severity,
where, what}], need_more?}` (`parse_static_review`), retries once on invalid JSON, and takes one
`need_more` second pass before giving up - all counted as one round. `start_reviewer()` tries this
first when rotation picks `review-static`, and falls back to the existing agent-room reviewer (now
switched to rotation's own lane, not a hardcoded `"review"`) when the lane is missing, both attempts
fail to validate, or the bundle is over the cap - each case logged once via a per-task flag. **Live
replay:** vicus-prod-47 (479478ed), branch `task/vicus-vicus-prod-47-no-checkout-decbf9ea` (not
merged) - one real, read-only bundle (129,013 chars, under the cap) and one real completion on
`review-static` returned valid JSON (`{"verdict": "ok", "findings": []}`).

**(4) Arbiter.** `repeated_disputed_findings()` matches a finding across the last two rounds by
`(where, normalised what)`; `maybe_run_arbiter()` sends the bundle, both rounds' findings and the
room's own claim (`outcome_note`) to lane `arbiter` once, validates `{rulings:[{finding, upheld,
why}]}`, and is capped at `ARBITER_DAILY_CAP` (default 5) via a rig-wide daily counter
(`arbiter-daily.json`, the same shape `automerge_daily_count` already uses) - the "1 per task per
round" cap falls out structurally, since `land_review_round()` calls it at most once per landed round.
`apply_arbiter_rulings()` drops dismissed findings from the round; rulings are recorded on the card
(`arbiter_card_publish`) and in `review["arbiter_rulings"]`. No real repeated-dispute case existed in
the three named rooms to replay live, so this is proven by the 6 arbiter/land-review-round tests
(`tests/test_review_that_converges.py`) rather than a live call.

**(5) Implementer escalation.** `escalate_implementer()` fires once `auto_fix_rounds >=
AUTO_FIX_ROUNDS_MAX` and (`test_green is False` or the preview build failed), switches the room to
`escalation_lane()` (`reasoning`, or `plan-paid` only with a nonzero budget) via `switch_and_verify`,
delivers one more fix round, and records `escalated: true` / `escalated_lane` so it never fires twice.
`land_review_round()` calls it whenever `auto_fix_round()` itself refuses (round budget spent).
**Live replay:** kontrl-tariff-34 (3e0b594c)'s own stored record - `auto_fix_rounds: 2`,
`test_green: False` - `escalate_implementer()` on a scratch copy (real `switch_and_verify`/
`deliver_review` stubbed to no-ops so the real, still-open room was never touched) returned `True` and
recorded `escalated_lane: "reasoning"`; the live record itself was re-read afterward and is
unchanged.

**Proof, in full.** All three replays above ran with `bridge.py`'s own functions inside the
`oh-telegram` container (`docker exec ... python3 -u -`, `RUN_SNAP_DIR` pointed at a scratch copy of
the three goal records, never the live `SNAP_DIR`); the live records for pie-js-12 and kontrl-
tariff-34 were re-read afterward and confirmed unchanged. 46 new tests
(`tests/test_review_that_converges.py`) cover every rule (verdict-by-rule's six cases including
`nit`, rotation's four cases, static-review JSON validation and its retry/need_more/fallback paths,
the arbiter's matching/dismissal/cap, escalation's five cases, and four `land_review_round` integration
cases reproducing the pie-js-12/kontrl-tariff-34 shapes plus both arbiter outcomes); one existing test
(`test_auto_fix_loop.py::test_changes_with_findings_starts_the_auto_fix_loop`) was updated to give its
finding fixture a real `severity` - the old bare-text fixture relied on the auto-fix loop trusting the
model's verdict word regardless of finding content, which item 1 deliberately ends. Green on Windows (1 failed, 1112 passed, 1 skipped) and on a Linux scratch clone on 109 (11 failed/30
errored, 1073 passed) - in both, every failure/error (`test_model_plan_selection.py` x10,
`test_task_branches.py::test_release_worktree_recovers_a_link_that_does_not_point_back`, and on Linux
`tests/tier3/*`, which needs a live server and Playwright browsers this scratch venv does not have) is
pre-existing on unmodified `origin/main` in the identical environment - confirmed by running the same
files against a second, untouched clone from the same bundle (10 failed for `test_model_plan_selection.py`,
the same 1 for `test_task_branches.py`, 11 failed/1027 passed with `tier3` excluded on both sides).
Zero new failures from this task's changes on either platform.

**Deployed:** `bridge.py` (md5 `48a777c4`) and `data/tools/goal-watch.py` (md5 `45f344fe`) written in
place on 109, `docker restart oh-telegram`; logs show `events_loop` (and this task's own
`sweep_stale_changes_verdicts`/preview/gate code) running within ~1s of the webhook listener starting,
well inside the 2-minute bar fix 508900a (archive: «fix: the bridge starts its work loop before probing every Telegram…») set, no tracebacks. The live bridge had drifted from
`origin/main` before this task started (an unfinished install of `apply_conflict_patch`'s own
integration-worktree redesign, referencing `rig-bridge-2026-09-28`/`rig-bridge-writeup-2026-09-28` -
not this task); the deployed and committed file is that live base plus this task's changes, restoring
repo/live parity rather than regressing the pending redesign.
