# Role contracts: do the rig's role agents work, and would per-task role rules help rooms finish?

2026-10-14. An independent audit. It is read-only apart from this note, and it was made against the deployed HEAD (`4c7117e7` (archive: «tests: ratchet baselines for the hypervisor-only scripts (no…»)).

**Question (owner).** Do the planner (scout and splitter), the stage-0 test writer, the worker and the reviewer with the arbiter
work correctly? Would formal per-role rules, written into each task, help rooms finish?

**Short answer.** No, the roles do not work correctly together. Each role's rules are mostly sensible on their own, but they contradict each other at
four seams, and the loops come from those seams, not from weak models:

1. The splitter measures intermediate stages with the whole task's check.
2. The stage-0 gate accepts a test that does not load.
3. The reviewer is not told the worker's file scope, and one fallback even re-admits findings outside the diff.
4. The arbiter and the repeat counter disagree about what "the same finding" is.

Formal per-task rules help only where a mechanical check enforces them. Most of the contract fields already exist (`files`, `check`,
`check_expect`, `check_result`, `acceptance`). What is missing is the reviewer and planner reading them, and four gates.

## 1. Evidence base

- **Goal records.** `devtools:/opt/stacks/oh-telegram/data/run-snapshots/*.goal.json[.gone]` modified in the last 14 days: 237 rooms, 208 with a
  task, 55 distinct tasks.
- **Plan records.** `/var/lib/review-server/plans/*.plan.json`, 23 in the window.
- **Logs.** `journalctl -u rig-autodispatch`.
- **Task files.** The project mirrors `apphost:/srv/git/{kontrl,vicus,pie-js,php-foundation}.git`. There is no `@foundation` mirror.
- **Caveat.** `review_rounds_history` keeps only the last 5 rounds per room, so the finding-level counts are lower bounds. `review_round_log`
  (verdict sequence) is longer but exists on only part of the rooms.

| Window totals | Value |
|---|---|
| Rooms with a task / tasks | 208 / 55 |
| Tasks with a merged room | **14 of 55 (25%)** |
| Review rounds | 519. 14 rooms had 10 or more rounds. |
| Outcome `done` claims / of them merged | 68 / 13 |
| Rooms by kind: rooms, rounds, merged | stage 0: 25 rooms, 58 rounds, 4 merged · later stages: 63, 122, 7 · unstaged: 118, 339, 4 |
| Four families named by the owner | vicus-e2e-60: 15 rooms, 80 rounds, 1 merge (the invented stage 0) · pie-js-30: 5 rooms, 38 rounds, 0 merges · kontrl-e2e-61: 8 rooms, 1 merge (stage 0) |

## 2. Per role: failure modes, what it is told, where the rule is missing or contradicts another role's rule

### 2.1 Planner (scout + splitter)

**Told:**
- **Scout.** `rigcore/scout.py` `SYSTEM`, one completion on the `lead` lane: "`check` is ONE command that fails before the work and passes
  after it … leave it empty when no runnable check can prove the work".
- **Splitter.** `rigcore/split.py` `SYSTEM`: "every stage has its own `check`: ONE command that fails before the stage and passes after it".
- **When the scout finds no check.** It builds stage 0 by rule (`make_stage0`). It then tells the splitter, in `split_extra`: "the rig makes the
  LAST stage's check `<stage-0 check>`; every earlier stage needs a check that can go green after it using the stage's own files".

**Measured (23 plan records):**
- 11 scouted small/medium, 7 split, 3 "person", 2 lane unavailable, 1 commit failure.
- **All 7 splits carry a stage 0.**

| Failure mode | Count | Samples |
|---|---|---|
| A later stage is measured by the stage-0 (whole-task) check | **11 of 22 later stages**. In 4 of 7 splits it is every later stage (8 of 8). | kontrl-e2e-61 s1–s4 (each edits one `tests/e2e/*.spec.ts`; all are measured by one PHP test that needs all six specs green); pie-js-30 s1 (`action-bar.ts`) and s2 (an e2e spec measured by a unit spec); vicus-e2e-60 s1; pie-js-29 s1 |
| A stage whose `files` cannot make its check pass | vicus-e2e-60 s1: `files` holds only `docs/TASKS/...md`, and the check is the s0 test (asserts 404, the app returns 200) | 1e1a45d4: 18 rounds; parked after the code lane ×4, strong, and last-chance (paid) |
| A measurement acceptance gets an invented unit test | kontrl-e2e-61 ("`e2e kontrl` green …"): s0 is a PHP test that parses a Playwright JSON report. vicus-e2e-60 (before `f620c9e0` (archive: «stage 0: a measurement acceptance is checked by its own command…»)): s0 asserted a 404. | 66c898ba, 287cb61d; 4a4224e9 |
| A measurement that the new rule still misses | `measurement.is_measurement` knows counts (`61 passed`) and timings only. "suite green" is not a measurement to it, so kontrl-e2e-61 would still get an invented test today. | — |

**Where the rules break:**
- **Contradiction P-1.** The splitter's prompt says every stage's check fails before *that stage* and passes after it. `run_split` overwrites
  the last stage's check with the stage-0 check, and `validate_plan(known_specs=…)` lets every stage name the stage-0 spec without owning it.
  The model takes that exemption on small splits, so stages 1..n-1 can never be green alone. The worker is then told "Nothing else counts
  as done".
- **Missing P-2.** No rule ties a stage's `files` to its check. A stage may own no file the check exercises.
- **Missing P-3.** No field marks a task as a measurement, and there is no runner for a whole e2e suite (`checkplan` maps
  `npx playwright test <one spec>` only), so a suite-level acceptance has no expressible check.

### 2.2 Stage-0 test writer

**Told:**
- **Steps** (`scout._stage0_steps`): "ONE test that FAILS on the current code … must execute and report the new test (red is fine; a crash or
  `No test files found` is not)".
- **Brief** (`review-server worker_brief`): "red is expected … Do not fix the task's code here".
- **Gate** (`gate/check.py`, `check_expect: runs`): it accepts any red run whose output `actions/result._TESTS_COUNT` calls "reported".

| Failure mode | Count | Samples |
|---|---|---|
| The stage-0 check is recorded **green** while the new spec **fails to load** | 2 of the 2 pie-js-30 s0 rooms with a check, plus probable cases in pie-js-25 and pie-js-29 (`… · 1 test file failed to load` next to "runs") | 357e08fd: 24 rounds, check "green", suite "811 passed · 1 test file failed to load". Its last three reviews all say "Cannot find module './pie-editor.js'". Also 85b26495: 12 rounds. |
| A stage-0 test crashes on a base parse error | 3 rooms | kontrl-e2e-61 66c898ba, 3f81a39d, e580220f (exit 255 on `tests/Unit/Tariff/BenefitsFieldTest.php:96`) |
| A red stage-0 test is merged into the project's master | 4 (vicus 4a4224e9, kontrl 287cb61d, pie-js 6386b7c1, 946dbdb2) | vicus's suite reads "1 failed, 306 passed" in every later room until the parked s1 ever lands |

**Where the rules break:**
- **Bug S-1.** The words promise more than the gate checks. The steps say "a crash … is not" a run, but `_TESTS_COUNT` matches vitest's
  `Test Files  1 failed (1)`, which is exactly what a module that fails to import prints. So the gate measures "the runner printed a
  number", not "the new test loaded and failed by an assertion".
- **Contradiction S-2.** In the reviewer's brief (`review/brief.build`), DONE reads "`<check>` passes, and: <acceptance>", even for
  `check_expect: runs`. The reviewer of a stage 0 is told the red-by-design test must pass.
- **Missing S-3.** Nothing asks the writer to prove the import before handing over. The `implementer_writes_tests` sub-agent has its own
  validate step, but the stage-0 room is never pointed at it.

### 2.3 Worker (task room)

**Told** (`host-scripts/review-server` `WORKER_BRIEF`, about 250 words, byte-stable):
- TASK and FILES: "FILES you may change: … Need another file? Write its path and why under `## Out of scope`. Leave that file alone."
- DONE WHEN: the check as ServerKit calls; "Nothing else counts as done".
- STEPS, RULES and FINISH.

**Standing skills:**
- `01-workspace.md` and `ws-tests`: "red first, then green", "find its callers".
- `00-defaults`: "verify each consumer".

| Failure mode | Count | Samples |
|---|---|---|
| `done` while its own (non-stage-0) check is red | **4 of 15** done rooms with a check | ed4cf939 (pf-03), 4c29a237 (pie-js-24-s18), 5e70572b (pie-js-25), 1e1a45d4 (vicus-e2e-60-s1) |
| `done` with no check while the suite is red and not explained by the base | 11 | e.g. 69368c1b, 9786c84f |
| `done` refused by the existing gate (`reject_done_over_bad_run`) | 19 refusals in 15 rooms | the gate works, but rooms re-claim |
| Blocked by the scope rule while the reviewer demands an out-of-scope edit | 3 rooms (kontrl-e2e-61 s0) | 3f81a39d's note: "rig constraints blocking out-of-scope edits … pre-existing syntax error in tests/Unit/Tariff/BenefitsFieldTest.php" |

**Where the rules break:**
- **Contradiction W-1.** The FILES line tells the worker to leave other files alone. The standing skills tell it to follow callers and
  consumers, and the reviewer may demand edits anywhere (2.4).
- **Gap W-2.** A `done` is a claim. The gate already refuses it on a red run, but nothing stops the next identical claim from costing another
  round.

### 2.4 Reviewer and arbiter

**Told:**
- **Brief** (`review/brief.py`): "Answer one question: does the diff do DONE, and break nothing else?" It carries a finding rule (blocker or
  major; `path:line` inside the diff; "**for a caller the diff should have changed, name that caller's path:line**"; no style; at most 5).
- **What it is not told:** the task's `files:` and `check_expect`.
- **Re-review** (`review/recheck.py`): only the since-diff and the earlier findings' files.
- **Arbiter** (`review/arbiter.py`): it runs only for findings repeated across the last two rounds, matched by `_finding_key` (exact `where`
  including the line, plus the full normalised text).
- **Reviewer choice** (`review/independence.py`): it changes model and lane per round for independence.

| Failure mode | Count | Samples |
|---|---|---|
| Verdicts in round logs | 131 changes, 79 ok, 11 no_verdict, 8 diagnosis | — |
| **ok → changes flips** (the reviewer withdraws its own approval) | **16 transitions in 10 rooms** | 1e1a45d4: verdicts `cooccccococccocccc` from a different reviewer model almost every round; 357e08fd and 85b26495 (pie-js-30); b76e8411 (poster-gen-01); 65c6e7df |
| A repeated finding (the same `finding_hash` as an earlier round) | 22 findings in 17 of the kept rounds | — |
| … of which reached the arbiter | **arbiter ran in 4 rooms in 14 days** (`arbiter-daily.json`: 1 on 10-13) | 1e1a45d4 R17: the arbiter dismissed "expects 404, gets 200" ("measurement only, no code change"). R18 re-raised it in other words, the exact-key match failed, and it went to the author again. |
| Blocker or major findings naming a file **outside `files:`** | **18 of 87 (21%)**, in 9 rooms | most name files the branch itself touched (legitimate "revert this"); kontrl-e2e-61 66c898ba and e580220f demanded a base syntax fix in `tests/Unit/Tariff/BenefitsFieldTest.php:96`; vicus 98ecf35d and 1e1a45d4 demanded a change to the s0 test |
| Findings dropped as unanchored (cumulative `review_dropped`) | 62 (style 4, minor 3, over cap 1, out of scope 0) | the anchor rule works; the fallback below undoes part of it |

**Where the rules break:**
- **Contradiction R-1.** The reviewer is never given the FILES that the worker is held to.
- **Bug R-2.** `land_review_round`'s "filtered_all and lost" fallback re-admits a blocker or major finding that names any `path:line`, even one
  outside the diff and outside `files:`. That is how the kontrl base-syntax demand reached a room that was forbidden to make it.
- **Contradiction R-3 (same as S-2).** For a `check_expect: runs` stage, DONE says "passes".
- **Contradiction R-4.** "The same finding" has two definitions: `_finding_key` (arbiter) and `finding_hash` (repeats and the ladder). The
  arbiter therefore sees almost nothing that the ladder counts as a repeat.
- **Missing R-5.** No reviewer is held to its own earlier verdict. The rotation picks a new model each round, and nothing asks two verdicts
  on the same work to agree before a flip lands.

### 2.5 The task-file format today (project mirrors, main branches)

| Field | kontrl /58 | vicus /64 | pie-js /89 | php-foundation /4 |
|---|---|---|---|---|
| acceptance | 58 | 64 | 89 | 4 |
| files | 10 | 3 | 24 | 1 |
| check | 10 | 3 | 24 | 1 |
| check_expect | 2 | 0 | 3 | 0 |
| steps / assumptions | 10 / 12 | 0 / 0 | 19 / 22 | 1 / 1 |
| depends_on | 16 | 5 | 53 | 1 |
| check_result, kind, scope, out_of_scope, test | 0 | 0 | 0 | 0 |

- `files` and `check` exist almost only on rig-written stage files.
- Hand-written and measurement tasks carry `acceptance` alone.
- No field says what kind of task it is, what a reviewer may ask for, or what a stage-0 test must satisfy.

## 3. Would formal per-role rules in each task help?

Only where a script enforces them. Text alone does not help: every loop above happened while the relevant rule was already written
somewhere. "Touch only the files listed" is in the stage body. "A crash is not a run" is in the stage-0 step. "A check that fails before
the stage" is in the split prompt. The models obeyed one role's text and collided with another's. So the design is:

- **One contract block per task.** It is derived from the front matter, rendered by one function in a fixed field order, and given
  **byte-identical** to the worker, the reviewer and the arbiter.
- **Per-role briefs that are constant text.** They are cacheable; the measured provider cache share for room prompts is about 59%. The
  briefs only say how to read the contract.
- **A gate for every contract line.** It drops or refuses mechanically, so no contract line is left to model compliance.

### 3.1 The contract fields

Existing fields are reused. Only `kind` and `out_of_scope` are new, and both can be derived when absent.

```yaml
kind: change | measurement | stage0      # NEW; derived when absent: -s0- id -> stage0; measurement.is_measurement or a
                                          #   suite-level acceptance -> measurement; else change
acceptance: one sentence                  # exists: what done means, in words
check: <one runnable command>             # exists: what done means, mechanically
check_expect: green | fails-by-assertion  # exists as `runs`; `runs` is redefined (S-1) and kept as an alias
check_result: "61 passed, 18 skipped"     # exists (written by split since f620c9e0 (archive: «stage 0: a measurement acceptance is checked by its own command…»)) - a measurement's expected line
files: a, b, c                            # exists: the only files the room may change AND the only files a finding may name
out_of_scope: [path - why]                # NEW, written by the room (today: a `## Out of scope` body section) and by the
                                          #   rig when it drops an off-scope finding; the parent/next stage reads it
```

What each role may do is not written per task. It follows from these fields by one rule per role:

| Role | Reads | Contract (one line each) | Enforced by |
|---|---|---|---|
| Planner | acceptance, kind, files of the parent | every stage owns a check that its own `files` can turn green; only the last stage carries the parent's check; a measurement gets its command, never a test | `split.validate_plan` (new rule P2), `measurement.stage0_problems` (exists) |
| Stage-0 writer | kind=stage0, check, files | the new test loads and fails **by an assertion, by name**; it fixes no code | the `check_expect` gate (P1) |
| Worker | files, check, kind | change only `files`; `done` only with the DONE WHEN calls green on the head; an extra file goes to `out_of_scope` | `gate/rounds.worse_reasons` (exists), `reject_done_over_bad_run` (exists), the check gate (exists) |
| Reviewer | files, acceptance, check, check_expect, diff | a finding is anchored in the diff, in `files`, and about the acceptance or a red check; anything else goes to `out_of_scope` | `review.anchors` (exists) plus the new scope filter (P3) |
| Arbiter | findings, both verdicts | it settles any disagreement between two verdicts on the same work | `finding_hash` key plus the flip trigger (P4) |

### 3.2 The briefs

Constant text, in the system prompt or skill, so it caches. Each is under 80 words. Only the contract block differs per task.

- **Planner (split/scout `SYSTEM`, appended):** "Each stage has its own check that its own files can turn green. Do not reuse the
  task's final check before the last stage. If you cannot give a stage its own check, merge it into the next stage."
- **Stage-0 writer (stage body):** "Write one test. It must LOAD and FAIL BY AN ASSERTION: `1 failed` with the test's name. `failed to
  load`, `Cannot find module` and `is not a function` are not done. Import only what the module already exports; if what you need is not
  exported, assert through the public entry instead. Change no other file."
- **Worker (`WORKER_BRIEF`, unchanged except one line):** "The reviewer is held to the same FILES. A finding outside them is not yours:
  write it under `out_of_scope` and continue."
- **Reviewer (`REVIEW_BRIEF`):** "The author may change only FILES. A defect outside FILES or outside the diff is not a finding: put it
  in `out_of_scope`. For `check_expect: fails-by-assertion` the test is red ON PURPOSE: judge only whether it loads and tests the
  acceptance."
- **Arbiter (`ARBITER_SYSTEM`):** unchanged. It now receives the disagreeing verdicts too.

## 4. Ranked proposals

The ranking is by expected effect on rooms finishing. Each proposal is task-sized. The effect estimate is the measured loop it would have
cut in this window. It is not a forecast of future merges.

### P1. The stage-0 gate requires "loads and fails by assertion" (S; new rule in an existing gate)

**Change:**
- In `gate/check.py`, a red step under `check_expect: runs` is accepted only when the run reports at least one **failed test**
  (`counts["failed"] >= 1`) and the spec is not in `_failed_files` with a load error. `actions/result.load_failure` exists (since 464c2d7d (archive: «gate: layer for basebroken, validate re-looks after restoring the…»))
  and can be reused for this.
- Make the stage-0 brief line and the step text say the same thing (3.2).
- `brief.build` gives a `runs` stage the "red on purpose" DONE (fixes S-2 and R-3).

**Expected effect:**
- It stops the pie-js-30 class at the first head instead of after 12 to 24 rounds: 36 rounds in 2 rooms here.
- A stage 0 that cannot load never merges, so no unloadable test reaches master.

**Risk:**
- vitest prints different summaries per version, so the rule must be calibrated on stored outputs (the `check_history` lines and
  `/sk-raw/*.txt`).
- A test file with several cases where one loads but errors would still pass, which is acceptable.

**Deletes:** the "reported means ran" assumption for `runs`.

### P2. The splitter refuses intermediate stages measured by the whole-task check (S; a rule in `validate_plan`)

**Change:**
- In `validate_plan`, the `known_specs` exemption applies to the **last** stage only.
- Any earlier stage whose check is the stage-0 or parent check, or whose `files` contain nothing the check runs or (for a PHP filter or a
  vitest spec) imports, is refused with "give stage N its own check, or merge it into stage N+1". The existing redo then asks again.
- A stage with only `docs/` files and a test check is refused.

**Expected effect:**
- It removes the structurally impossible stages: 11 of 22 later stages in the window, and every later stage in 4 of 7 splits.
- Those include vicus-e2e-60-s1 (18 rounds and a paid last-chance attempt, then a park), kontrl-e2e-61 s1–s3, pie-js-30 s1 and s2, and
  pie-js-29 s1.

**Risk:**
- More splits end as "person" while the model learns the rule. Allowing a merged single stage (`min_stages=1` exists for the scout) keeps
  most of them dispatchable.

**Deletes:** the per-stage reuse of the stage-0 check through `known_specs`.

### P3. Reviewer findings are confined to the contract's scope (S–M; wire existing data into the existing filter)

**Change:**
- Pass `files:` (already in `task_facts`) into `review.brief.build` (one FILES line) and into `land_review_round`.
- A blocker or major finding whose path is in neither the diff nor `files:` is **dropped from the fix list** and recorded under
  `out_of_scope` on the card and in the task file.
- When it names a base failure that `basebroken` already measures, it goes to the existing base-broken notice instead.
- Remove the "caller the diff should have changed" sentence from `FINDING_RULE`. Narrow the "filtered_all and lost" fallback to paths in
  `files:`. A broken caller is caught mechanically by the test gate's suite run, not by a reviewer's guess.

**Expected effect:**
- It ends the kontrl-e2e-61 deadlock (3 rooms) and the vicus s1 demand to edit the s0 test (2 rooms, 18 or more rounds).
- 21% of kept findings named files outside `files:`. Most are about files the branch touched, which stay findings ("revert it").

**Risk:**
- A real defect in an unlisted caller is no longer sent to the author. It goes to `out_of_scope` and the suite gate instead.
- On tasks with no `files:` (about 75% of hand-written tasks) only the diff rule applies, so behaviour there does not change.

**Deletes:** the caller clause and the off-diff re-admission.

### P4. One verdict per head; a flip goes to the arbiter (S; re-key one function, add one trigger)

**Change:**
- (a) `arbiter.repeated_disputed_findings` uses `findings.finding_hash`, the key the repeat counter and the ladder already use. Today only
  4 rooms ever reached the arbiter, while 22 findings repeated.
- (b) When a round's verdict reverses the previous **landed** verdict (ok → changes), and the head changed only by the author's fix round,
  the new findings go to the arbiter before they reach the author. The arbiter's dismissal stands for the finding's hash for the rest of
  the task, so a reworded re-raise is dropped by rule.
- (c) Re-reviews of one task keep the first independent reviewer lane unless it is void. This is a `pick_for_task` preference, not a new
  mechanism.

**Expected effect:** it cuts the 16 ok→changes transitions in 10 rooms, and 1e1a45d4's six flips over 18 rounds.

**Risk:**
- The arbiter is daily-capped (`ARBITER_DAILY_CAP`). If flips exceed it, the fallback is today's behaviour.
- A stable lane reduces reviewer diversity; independence from the author is kept.

**Deletes:** `_finding_key` as a second definition of "the same finding".

### P5. Measurement tasks get a kind and a runnable suite check (M; extends `measurement.py` and `checkplan`)

**Change:**
- Add `kind: measurement` (derived when absent): counts, timings, **or** "`<suite> <app>` green" style acceptances.
- In `checkplan`, map `e2e <app>` and `tests <app>` (the forms task files already use in backticks) to the whole-suite ServerKit calls,
  with their counts. `measurement.command_of` then finds a runnable command, and `holds()` closes tasks whose base already measures as
  required (the code exists since `f620c9e0` (archive: «stage 0: a measurement acceptance is checked by its own command…»)).

**Expected effect:**
- No invented unit tests for suite-level acceptances: kontrl-e2e-61's s0 and its four unworkable stages.
- vicus-e2e-60's family would have been closed by `holds()`: the master measured 62/18 against a required 61/18.
- That family was 80 rounds and 15 rooms.

**Risk:**
- Whole e2e suites take 10 to 16 minutes per run. `STEP_TIMEOUT_S` and the measurement TTL need raising for this kind only.
- The base run happens once per head (`basebroken.measure` pattern).

**Deletes:** the "contradiction: name it in `check:`" park for suite-level measurements.

### P6. One contract renderer for every role (S; refactor `prompts.task_block`)

**Change:**
- `prompts.contract_block(meta)` renders TASK / KIND / FILES / DONE WHEN / EXPECT in a fixed order.
- `worker_brief`, `fix_round_goal`, `review.brief.build` and `arbiter.build_arbiter_prompt` all embed it. It goes at the end of a constant
  role text, so the cached prefix grows instead of shrinking.

**Expected effect:**
- It removes the contradictions S-2, R-1 and R-3 at the source (one text, four readers).
- It is a prerequisite that makes P1 and P3's wording consistent.

**Risk:** low. The worker brief is already byte-stable, and the change has to keep it that way (no clock, no counter).

**Deletes:** the reviewer's separate DONE wording in `brief.build`, and the duplicate `done_when` fallback in `review-server`.

### P7. Repeat `done` claims and red stage-0 merges (S; extend existing gates)

**Change:**
- (a) `reject_done_over_bad_run` already refused 19 claims in 15 rooms. After the first refusal on a head, a second `done` on the **same
  head** is not delivered as a new round; the room is reminded once with the refusal text.
- (b) A stage-0 branch merges only together with, or after, the first stage whose check it makes green. Otherwise its red test lands on
  master: this happened 4 times in the window, and vicus's suite read "1 failed" for every later room.
  - Option A: carry stage 0 as the base of stage 1's branch.
  - Option B: merge it as `skip`/`todo`, unskipped by the last stage.

**Expected effect:**
- (a) removes the rounds now spent re-claiming on 4 of 15 checked `done` rooms.
- (b) removes a cross-task red base.

**Risk:**
- (b) changes the merge order of stages, so it needs the owner's choice between options A and B.

## 5. What exists and needs only wiring, and what is new

| Piece | State | Where |
|---|---|---|
| `files`, `check`, `check_expect`, `check_result`, `acceptance`, `steps`, `assumptions` | exist in the format and the brief | `split.render_stage`, `review-server worker_brief` |
| File scope for the worker | exists (brief line, `rounds.worse_reasons`) | `gate/rounds.py` |
| File scope for the reviewer | **missing**: wire `task_facts.files` (P3) | `review/brief.py`, `review/reviewer.py` |
| Anchor, style and severity filter | exists | `review/anchors.py` |
| Off-diff re-admission fallback | exists and is **harmful**: narrow it (P3) | `reviewer.land_review_round` |
| Re-review scoping | exists | `review/recheck.py` |
| Arbiter | exists, but is keyed wrongly and has no flip trigger (P4) | `review/arbiter.py` |
| Repeat detection (`finding_hash`) | exists; becomes the only key (P4) | `findings.py` |
| Stage-0 "runs" gate | exists, **too weak** (P1) | `gate/check.py`, `actions/result.py` |
| Fail-to-pass proof of a green check | exists | `gate/base.fail_to_pass` |
| Base-broken detection | exists since 10-12; route reviewer findings to it (P3) | `basebroken.py` |
| Measurement stage 0, `holds()` closing | exists since 10-13; extend detection and runners (P5) | `common/measurement.py`, `onbase.py` |
| Stage-check ownership rule | **new** (P2) | `split.validate_plan` |
| `kind`, `out_of_scope` fields | **new** (small) | `common/taskfile.py`, the contract renderer (P6) |
| `done` refusal | exists; add the same-head dedupe (P7a) | `reviewer.reject_done_over_bad_run` |

**Order.** Do P1 and P2 first: both are small, independent and remove impossible work before any room starts. Then P3 and P4 (review
loops), then P6 as the cleanup that makes the wording single-sourced, then P5 and P7.
