---
id: rig-gate-2026-10-04-a-check-is-measurable-before-dispatch-and-fail-to-pass-after
project: free-llm
source: analysis
severity: high
evidence:
  - "docs/research/2026-10-04-orchestration-ideas-review.md, idea 6 corrected: unmeasurable checks are the measured merge blocker (SMS row 12: pie-js `unit` refused on a component, fixed in b4d6ac8 (archive: «fix: a component's check is measured, one project limit for every…»)). The scout (`scout.py` SYSTEM) and the splitter (`split.py` SYSTEM) require the check's spec to be one of the stage's own files, so most stage checks name a test the stage itself writes: red on base proves nothing, green on base for an existing test proves nothing either."
  - "Dry run on the live open task files of the projects under /opt/data/cloud/mega/Domains on 109, 2026-10-04, before any code: 40 open tasks, 12 of them stages, 34 with no `check:` (untouched), 6 with one. Rule 1 holds 1 of 6 (components/pie-js pie-js-24-s15-s5-image-e2e: `npm run test:e2e -- objects-image.spec.ts`, npm arguments are not passed on). Rule 2: 1 of 6 names a test that already exists and would be run on the base (vicus-prod-47-s3-cancel-hidden-on-free, playwright), 4 create their own test, 0 are bare suites. Rule 3 needs runs after an attempt, so it has no dry-run count."
acceptance: "(1) Before a task or stage is dispatched, one function (`rigcore.common.measure.unmeasurable`) answers whether its `check:` can be measured at all: the project kind sk-run reports (component or application), the sk-run verb each runner call is sent as, the runner present in the checkout. The dispatch guard (rig-autodispatch `judge_task`, review-server `dispatch_task`), the scout's and the splitter's validation and the gate all call it. (2) `unmeasurable` holds the task before any room opens, with a Ukrainian reason on the panel (`rigcore.panel.holds`). (3) A check whose test file already exists on the base is run once on the base (`rigcore.onbase.red_on_base`, cached per base commit and line): green holds the task as 'already done or vacuous'; a red run with no test report holds it as proving nothing; a check that creates its own test passes; a bare suite or build is exempt, marked 'regression only', and the panel says so. (4) After a green check on a head, for a stage that CREATED its test, the gate runs the new test on the base code in a scratch worktree at the merge-base plus the head's test files (`rigcore.gate.base.fail_to_pass`), and removes the worktree afterwards also when the run fails. Green there turns the check red and merge_why says, in Ukrainian, that the test does not test the change. A run that could not be made is recorded (`check_f2p: unmeasured`) and asked again, never a verdict. (5) No model call is added. (6) Proof in a 109 slot: unit tests for each rule with component- and application-shaped fixtures, and a tier-2 test on a real scratch git repo for fail-to-pass including worktree cleanup."
generated_by: independent-review
proposed_on: 2026-10-04
---

# A check is measurable before dispatch and fail-to-pass after

Idea 6 of `docs/research/2026-10-04-orchestration-projects-survey.md`, in the corrected form of
`docs/research/2026-10-04-orchestration-ideas-review.md` ("The first three to build", item 1).

The owner's correction of the review's item 4: a bare suite or build check (`npm test`, a build) is not rejected by
`split.validate`/`scout.validate`; it is exempt from red-on-base by nature and marked "regression only".

## Outcome

Implemented on branch `worktree-agent-ab538387943b9652f`; **not installed**. Install order: rigcore first
(`devtools-stacks/rig-core/install --ref <sha>`), then `rig/.check-measurable-before-dispatch-2026-10-04.py --host devtools
--apply` (rig-autodispatch, review-server, the Now page), then `systemctl restart review-server`. rig-autodispatch is run by
a timer and picks it up on its next tick.

What changed:
- `rigcore/common/measure.py` (new): `unmeasurable`, `runner_facts`, `base_class`, `specs_of`, `kind_of`, and `tests_reported`
  (moved from `gate/check.py`). `checkplan.plausible` is deleted: it was the same question asked of the project kind only.
- `rigcore/onbase.py` (new, host-safe): `dispatch_verdict` is what both dispatch guards ask; `red_on_base`; `run_steps`.
- `rigcore/gate/base.py` (new): `fail_to_pass` with the scratch worktree and its cleanup. `gate/check.py` asks the one rule
  before it runs a check, and calls `prove_new_test` after a green one.
- `rig-autodispatch`: hold codes `check_*`, `judge_task` holds what cannot be measured, `pick_after_split` runs the base once for
  the task about to go (cached in the state file under `check_base`). `review-server` `dispatch_task` refuses the same.
- `panel/holds.py`, `panel/now.py`, `pages/now.html`: the Ukrainian lines and the "regression only" note.

Not done, said plainly:
- The base run and the scratch worktree were proved on a fake ServerKit and a real scratch git repo in a 109 slot, not on a live
  stage, because nothing was installed. How `sk-run --in=<key>` treats a worktree it did not create, and whether a PHP
  application's tree needs `sk-worktree prep` first, is first measured at install.
- The review's `check_base: red|green|unmeasured` field "in the plan record" is kept in rig-autodispatch's state
  (`state["check_base"][key]`) and in the held group the panel reads, not in the split plan record.
- A PHP check on a component (`vendor/bin/phpunit` on a package such as poster-gen) is now `verb_refused`: sk-run takes no
  `phpunit` verb for a component, so the gate could never have measured it. Held before a room, as intended; making sk-run run
  it is the existing `rig-bridge-2026-09-23-a-component-rooms-run-can-never-be-measured`.
