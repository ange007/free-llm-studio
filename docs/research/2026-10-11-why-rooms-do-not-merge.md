# Why rooms do not merge (2026-10-11)

Analysis only. Code read at `f4ac6b4f` (archive: «file: VM 105 reset - the host's own memory headroom at the time») (the installed line). Live evidence was read on 109 at about 20:00 UTC:
the panel `GET /api/dash/rooms` (40 conversations, 38 of them work), every goal record (`rigcore.records.iter_goals`, 70
records, with chat ids stripped), the canvas events of the reviewer and heir rooms that still exist, and 30 h of journal from
`goal-watch-run`, `rig-worktree-gc`, `rig-autodispatch`, `room-outcome-audit` and `oh-telegram`. Nothing on any host was
changed.

## Short answer

Most rooms that do not merge are not refused for their own code. Four rig mechanisms stop them before or after a review
that could have approved them:

1. **The review never gets a fair read (6 rooms).** `rig-worktree-gc` removes the trees of finished rooms whose branches are
   still waiting for review or merge, every hour: 304 removals across 96 room trees in 30 h. A reviewer started in such a
   tree finds `fatal: not a git repository`. Its brief tells it to answer `diagnosis`, so the rig records a rejection. For
   pie-js branches, 99 % of the diff is regenerated `examples/*.js` bundles. The static reviewer gets the first 200,000
   characters of that diff, never sees the code change, and also answers `diagnosis`. A `diagnosis` with no findings is a
   dead end: there is no fix loop, no retry, and the card says "рев'ю просило правки".
2. **The base is red or cannot be measured (4 rooms in the window, 9 among all records).** The `libs/@foundation` workspace
   test script stops at the first red package. `base-state` is red on the base, so `app-kernel` and `app-widgets` are never
   measured, and "unknown is not green" keeps every such room closed. In vicus, the base run is cached as **green** at a head
   that contains the stage-0 test that was merged red on purpose, so `test_vs_base` never forgives that test in any vicus
   room.
3. **Fix rounds that never run (4 rooms).** A clean-round heir is created paused, makes at most one call (blocked by the
   `safe-code-changes` hook), and then sits paused for hours while holding the project slot. One strong heir ran 300 calls and
   committed nothing. The next review repeats the same findings, the rounds run out, and the room is lost to "author ignored
   findings", which is wrong: no author ever ran.
4. **Genuine author failure (9 rooms).** The reviewer was right, and the model did not fix within 2 rounds (or never wrote
   the test). This is the residual that a better author lane would address. It is not a review defect.

The reviews themselves are mostly good. In the 8-verdict sample, the findings from kimi-k3, Qwen3.8 and gemini were real
and actionable. The noise came from infrastructure (a missing tree, a truncated diff), not from the models.

## 1. Evidence table: the last finished, paused or errored task rooms

Window: task rooms created 2026-10-03 to 2026-10-11 that are not running. "R" means review round. "Fix" means an automatic
fix round. "Repeat" means a finding hash already raised by an earlier round (`review_finding_seen`). Cause codes are
explained in section 4.

| room | task (short) | what review asked | fix round ran? what changed | next review | why no merge | cause |
|---|---|---|---|---|---|---|
| 4a4224e9 | vicus-e2e-60 s0 | R1 ok | - | - | **merged** | - |
| 46776e81 | vicus-prod-47 s3 | R1 kimi: `test.skip(!await expect())` type error; no free-tariff case (both real) | yes, same room, test fixed | R2 ok | **merged** | - |
| 6386b7c1 | pie-js-25 s0 | R1 no verdict, R2 ok | - | - | **merged** | - |
| 4f10b259 | foundation-test-12 | R1: vue alias dropped (real) | yes, ce6c22e | R2 ok | approval for ce6c22ed; the branch then moved to f155f2eb and was never re-reviewed | F |
| f87a8e05 | pf-03 | R1 kimi: unimported `#[Test]`, empty test bodies (real) | yes, code lane | R2: 3 **new** real defects (`assertViewIs` on TestCase, `Mail::assertSentTo`, a hash compare that can never match) | R3 (deepseek): "current branch is master" plus "investigate syntax" (noise from the tree); rounds spent; run red | E (+A) |
| ed4cf939 | pf-03 | R1 Qwen: empty `tests/skeleton/bootstrap/app.php`, `defineDatabaseMigrations` removed (real) | fix handed to heirs (below) | R2 repeats R1 (`repeat_of: 1`) | head stayed at 4438b45; `repeat_escalations` 1 | D |
| bd92c10d | pf-03 (heir, strong) | inherits R1/R2 | **ran 300 calls / 11.5 M tokens / 12 h, no new commit** (snapshot head still 4438b45) | - | handed over to e32cb818 | D |
| e32cb818 | pf-03 (heir) | inherits | **created paused, 1 call (blocked by the hook), paused 13 h**; holds the php-foundation slot; resuming the parent gets 409 "e32cb818 is already on it" | - | never ran | D |
| 7ea86e9c | pf-03 (new attempt) | - | - | agent reviewer 31659da4 started 18:31; GC removed its tree at 19:07; "not a git repository" | `vendor/bin/phpunit` code 2; review pending in a vanished tree | A |
| a0596c99 | foundation-test-14 | R1 deepseek: `../../../../` escapes the repo (real) | yes, e552b76 | R2 ok; R3/R4 no verdict, then review stop | unmeasured: "app-widgets: not reached (stopped at base-state, red)" | C |
| 65c6e7df | foundation-test-13 | R1 no verdict, R2 ok | - | - | unmeasured (same base-state stop); stranded after 20 holds | C |
| 562023b5 | foundation-test-13 s0 | R1 ok | - | - | "said done, run not measured": app-kernel not reached (base-state) | C |
| 98cd42d0 | foundation-test-14 s0 | R1 ok | - | - | "said done, run not measured": app-widgets not reached (base-state) | C |
| 4c29a237 | pie-js-24 s18 | R1 kimi: inverted viewport transform, no ResizeObserver, cap 4096 vs agreed 8192 (all real) | yes, in room, 24 min | R2: the transform still inverted plus test files missing (real, deeper) | 2 rounds spent; check red (the test file does not exist) | E |
| 5e70572b | pie-js-25 s1 | R1 gemini: missing `describe` import; R2: try/catch swallows a failure, placeholder `expect(true)` (real) | yes | **R3 `diagnosis`, 0 findings** | dead end; f2p also says "the new test passes on the base - it tests nothing" | B (+E) |
| fd9b17b8 | pie-js-25 s1 | **R1 `diagnosis`, 0 findings** (static, lead) | - | reviewer refused later: "tree holds files that are not a git init skeleton" | dead end | B (+A) |
| 705f4e9a | pie-js-25 s1 (heir of 6ca9af88) | inherits R1 diagnosis | heir ran 194 calls, rail.ts fix | **R2 `diagnosis`, 0 findings** (static, lead) | dead end | B |
| 1cf5077c | pie-js-25 (heir of a8d917b9) | R1 kimi: bundles replaced by `// dummy`, PROJECT-MAP deleted (real) | yes, strong heir, be460f9 | **R2 `diagnosis`, 0 findings** from agent reviewer 2b20e2f8; GC removed the tree at 18:04 and 19:07 while two reviewers stood in it | dead end | A |
| 4301e134 | pie-js-12 s4 | R1 ok | - | - | **merge_ok true**, but automerge needs the preview: "refused DENIED: no tree of 'pie-js'" (GC 08:00, preview 08:02); waiting on the owner since 08:06 | A |
| b76e2cec | vicus-e2e-60 s0 | R1 `diagnosis`, 0 findings | - | - | the branch holds only the task-file copy; no test committed; red | E |
| 0f8744c9 | vicus-e2e-60 s0 | R2 kimi: "diff only adds the task-file copy" (real) | no | - | red | E |
| daa18ab8 | vicus-settings-59 | R1 nemotron: `GlobalSettingsUsageTest.php` does not exist (real: verified absent on the branch) | handed to heir ac432687 | - | suite red only on the base's stage-0 test; the check read **green on a missing file** | E |
| ac432687 | vicus-settings-59 (heir, strong) | inherits | **created paused, 1 call (blocked by the hook), paused since 09:27** | - | never ran | D |
| 95f97f28 | foundation-test-15 | - | - | - | room says partial; base-state crashes "red, no summary" | E |
| 7d26621a | foundation-test-15 | R1 to R4 **ok** (static, gemini-3.7-flash, 4 times) | - | - | its own head crashes base-state ("red, no summary"); unmeasured; canvas error | E |
| a1714b72 / ca1f717f | pie-js-23 | R1: the tools filter breaks other tools (major); R2: tsc `PieEditorAttributes` incompatible (real) | 2 rounds (reasoning, strong) | - | rounds spent | E |
| 50047881 / 066654c0 | pie-js-12 template | R4 ok (minors) then R5: 8 findings, 2 of them blockers on incomplete `loadFromJSON` / dropped commands | 1 round | - | 5 rounds; the record has both | E |

Superseded rooms, not counted: a8d917b9 → 1cf5077c, 6ca9af88 → 705f4e9a. Still running: 0c453112 (R1 real syntax error,
fix, R2 ok, run being re-measured). Older rooms with the same pattern as C: 9d3b8a54, 3be1fca4, f902e502, a3e0ad89 and
f63860d6, all `libs/@foundation` and all "not reached (stopped at base-state)".

### What review asked, round by round

- **Same findings repeated:** 1 task (pf-03, ed4cf939's R2 equals R1). The cause was not reviewer noise: the fix round
  produced no commit (D).
- **New findings each round:** f87a8e05, 4c29a237 and a1714b72. Each round dug one layer deeper into code that was really
  broken. The reviewer was right; the author could not converge in 2 rounds.
- **Reviewer noise:** f87a8e05 R3 ("current branch is master") and every 0-finding `diagnosis` (5 distinct rounds). All are
  infrastructure: a vanished or wrong tree, or a truncated diff.
- **Author ignored findings:** not observed directly. Where findings were not addressed, the author never ran (D).
- **Fix round never started:** e32cb818 and ac432687. Repeated findings after a fix round with no new commit: bd92c10d.
- **Ran out of rounds:** f87a8e05, 4c29a237, a1714b72/ca1f717f and 50047881/066654c0.

## 2. "Said done but red or unmeasured": room or base?

| room | line | whose red |
|---|---|---|
| 562023b5, 98cd42d0, 9d3b8a54, a0596c99, 65c6e7df, f902e502, a3e0ad89, f63860d6 | `<pkg>: не дійшов прогін (зупинився раніше на іншому пакеті: base-state, червоний)` | **base**. The `libs/@foundation` `test` script is `for p in base-state theme-core app-kernel app-widgets; do (cd $p && vitest run) \|\| exit 1; done`. On the base, base-state is "1 passed · 3 test files failed to load" (the kontrl `node_modules` dependency). `verdict_for_touched_packages` turns "no section" into `None`, which means unmeasured, forever. |
| 3be1fca4 | base-state "1 passed (1) · 3 test files failed to load" | **base**: the same counts as the base run (60c7b25c at 02:27) |
| 7d26621a, 95f97f28 | base-state "червоно, без підсумку" (red, no summary) | **room**: foundation-test-15 itself; its vitest.config change crashes before the report |
| 0c453112 | base-state red, a syntax error at vitest.config.ts:11 | **room** (fixed in its fix round) |
| daa18ab8 / ac432687 | vicus "1 failed, 306 passed": `VicusE2e60TwentyEightRedAfterYesterdaysWorkTest` | **base**. The stage-0 test merged on 10-06 is on master (5ec38b2), but `/data/base-failures.json` holds `vicus\|5ec38b2… green {}`. The base run on the canonical checkout passes it while room trees fail it (environment-dependent), and a green base entry is final, so `base_red_line` never matches. |
| b76e2cec, 0f8744c9 | the same vicus test | **room**: the stage-0 room's own expected-red test, but neither branch commits it |
| 69368c1b | vicus 38 failed | **room** |
| pf-03 (4 rooms) | `vendor/bin/phpunit` exit code 2 | **room**: an empty Testbench skeleton (`bootstrap/app.php` is 0 bytes) |

**11 rooms are blocked by the base rather than their own work**: 9 `@foundation` and 2 vicus. pie-js shows that the
mechanism works when the base is measured consistently: `test_vs_base` forgives the stage-0 spec on 4301e134, 5e70572b and
fd9b17b8, because the base was measured red there.

A design hazard sits underneath this. Stage 0 deliberately merges a **red** test into the base. Every other room in that
project then depends on the base comparison being exact, and in vicus it is not.

## 3. Are reviews good?

Sample of 8 verdicts, each judged against the branch or the record:

| # | room, round, reviewer | findings | judgement |
|---|---|---|---|
| 1 | f87a8e05 R1, kimi-k3 | unimported `#[Test]` attribute ×2; 6 empty test bodies | real, precise, actionable |
| 2 | f87a8e05 R2, kimi-k3 | `assertViewIs` called on TestCase; `Mail::assertSentTo` does not exist; the hash comparison can never match | real; each comes with the exact fix |
| 3 | f87a8e05 R3, deepseek (agent) | "current branch is master"; "rig reported syntax errors -> investigate" | **noise**: a tree problem, and a generic finding |
| 4 | ed4cf939 R1/R2, Qwen3.8 | empty `bootstrap/app.php`; `defineDatabaseMigrations` removed | real; the repeat is correct because nothing changed |
| 5 | 4c29a237 R1, kimi-k3 | inverted viewport transform; no ResizeObserver; 4096 vs 8192 | real, and tied to the task's acceptance |
| 6 | 5e70572b R2, gemini-3.8-flash | a duplicate assertion (rated **blocker**, which is overstated); swallowed timeout; placeholder test | 2 real, 1 severity inflated |
| 7 | 1cf5077c R1, kimi-k3 | the built bundles replaced by `// dummy` | real blocker: it would break every e2e page |
| 8 | 7d26621a R1–R4, gemini-3.7-flash (static) | none, `ok` four times | **missed**: the head crashes base-state; the static bundle said "no run recorded" because the run was unmeasured |

Plus daa18ab8 R1 (nemotron), "test file does not exist": real (verified), and it caught a gate false-green: the check
`php artisan test tests/Feature/GlobalSettingsUsageTest.php` was recorded "green (1 call)" on a file that is not there.

Ensemble: 46 review rounds since 10-05. kimi-k3 did 17 (6 changes, 6 no-verdict, 5 ok). gemini-3.7/3.8-flash on the
`lead` static lane did 15, including all 4 static `diagnosis` rounds. Today almost every first review goes to `lead`
(static, one completion). The independence check labels 11 of 46 rounds "lower-rated reviewer": the reviewer is rated below
the author. The agent reviewers on `reasoning` hit LiteLLM 408 timeouts (10 min each) and took 30–60 min to run their
first command. That delay is what let the hourly GC remove the tree under them.

Verdict on review quality: the findings are good, and the review *process* is not. Every bad verdict in the sample traces
to its input: a vanished tree, a truncated diff, or an unmeasured run shown as "no run recorded". None traces to a
model's judgement.

Secondary defects seen along the way:
- The `safe-code-changes` hook blocks the first terminal call of reviewer rooms (8ee2626b's `git branch --show-current`)
  and of heirs (e32cb818, ac432687), even though the reviewer profile has no skills to read.
- Duplicate reviewers: two reviewers of 1cf5077c ran at once (8ee2626b, then 2b20e2f8 after the watchdog "retired" a room
  that was still running).

## 4. Causes ranked by rooms lost

27 rooms counted; 3 merged.

| rank | cause | rooms | rooms where the rig was at fault | note |
|---|---|---|---|---|
| E | the author cannot fix real findings within 2 rounds, or never writes the test | 9 | 0 | model capability; reviews were right |
| C | base red or unmeasurable (workspace script stops at the first red package; a cached green base hides the stage-0 test) | 4 (9 among all records, plus every future `@foundation` room) | 4 | blocks even approved rooms (65c6e7df, 562023b5, 98cd42d0 are all review-ok) |
| D | the fix round never executes (heir paused at creation, or ran without a commit) | 4 | 4 | turns into "repeated findings → out of rounds" |
| A | the GC removes trees still needed by review, preview or measurement | 3 (+2 secondary) | 3 | includes the only approved, mergeable room (4301e134) |
| B | the reviewer sees bundle churn instead of the change; a 0-finding `diagnosis` is a dead end | 3 | 3 | the whole pie-js-25 family |
| F | approval for an old head, with no re-review after the branch moved | 1 | 1 | |

A and B are one problem from the room's side: **the review did not read the branch**. Together they cost 6 rooms, and they
cost the most valuable ones, because those had passing checks (4301e134 approved, fd9b17b8 and 705f4e9a with green task
checks). C, A and B together cost 10 of the 24 non-merged rooms where the rig, not the model, decided the outcome.

## 5. Proposals

Every proposal below is universal: none names a provider, a model or a project.

### P1. A review reads the branch, or it is not a round (fixes A and B: 6 rooms)

1. **Lock a tree while anything still needs it.** `rig-worktree-gc` already skips a tree that `git worktree list` shows as
   `locked` (its step 1). Proposed changes:
   - `rigcore.git.ensure_task_tree` and `rigcore.review.tree.ensure` run `git worktree lock --reason "rig: <role> <cid8>"`
     on the tree they hand out (reviewer, preview, measurement restore).
   - `rigcore.review.reviewer.retire_reviewer` and the merge or abandon paths (`merge/finish.py`) unlock it.
   - A room whose goal record has a branch that is neither merged nor abandoned keeps its tree locked.

   This also removes the hourly restore-and-remove churn: 304 removals of 96 trees in 30 h, with "not registered" 183 times
   and "broken" 121 times for trees the rig itself had just re-added.
2. **A reviewer that cannot stand on the branch is a void round, not a verdict.** Brief step 1 (`review/brief.py`
   `REVIEW_BRIEF`) currently says "call ... with state=diagnosis". Change it to a fourth tool state, `no_tree` (or reuse
   `no_verdict`), that `land_review_round` treats like `VERDICT_NONE`: no round counted, and one retry after
   `ensure_task_tree`.
3. **A `diagnosis` with no findings is void.** In `findings.verdict_by_rule` (or `land_review_round`), a `diagnosis` with
   an empty findings list becomes `VERDICT_NONE`. It then gets the existing `retry_void_round` on another model, and the
   card goes to the owner only on the second void. Today it is counted as a rejection that nothing can act on.
4. **Review input without generated files.**
   - `review/static.py` `_branch_diff_and_files` (and the agent brief's `git diff` line) exclude the paths
     `gate.hygiene.path_is_generated` already classifies (`examples/*.js`, `dist/`, `build/`, the project's
     `.freellm/readignore`) using `:(exclude)` pathspecs, and list them as one line: "regenerated: examples/pie-core.js
     (+4925/−…)".
   - When `head -c` still cuts, set `review_bundle_truncated` and fall back to the agent reviewer, instead of reviewing a
     prefix in silence.

   Measured: the pie-js-25 branches carry 891–948 KB of `examples/` diff against 4–8 KB of real change. The 200,000-character
   cut held only bundle churn. `path_is_generated` already returns true for every one of those files; only the review path
   ignores it.

**Expected effect:** the 6 A/B rooms get a real verdict. On today's evidence, 4301e134 auto-merges and fd9b17b8 and 705f4e9a
get a reviewable diff. Diagnosis rounds stop burning the round budget.

**Measure:**
- Daily count of review rounds with `verdict=diagnosis` and 0 findings. Today 3 of 17 distinct rounds (5 in the whole window); target 0.
- Reviewer rooms whose first terminal observation contains "not a git repository". Grep the canvas events; target 0.
- `rig-worktree-gc` "salvage-remove" lines for rooms whose branch is unmerged. Target 0.
- Preview "refused DENIED: no tree". Target 0.
- Merges per day.

### P2. Measure each touched package by itself, against the same base (fixes C: 4 rooms in the window, 9 overall)

1. **Change `rigcore/gate/tests.py` `component_gate_run` / `verdict_for_touched_packages`.** The rig should stop relying on
   a project's own sequential `|| exit 1` script. For a workspace library, run each **touched** package on its own (one
   sk-run invocation per package root, the same `package_roots` it already reads), so that a red package elsewhere cannot
   hide one the diff touched.
2. **Compare per package with the base** (`onbase.failures_on_base` keyed `project/package|head`). A package that is red
   only where the base is red reads "no new failure", exactly as pie-js does today.
3. **A cached green base is re-checked when a room's only failures are in test files the branch did not touch and that
   exist on the base** (`gate/tests.py` `base_red_line`). That case is a disagreement between environments, not a new
   failure. Re-measure the base once in the room's own runner (slot), and record the disagreement instead of keeping
   `state: green` as final. This closes the vicus case: a stage-0 red test on master, with the base cached green at
   5ec38b2.

**Expected effect:** the 3 review-approved `@foundation` rooms (65c6e7df, 562023b5, 98cd42d0) and the 2 approved stage-0
rooms become mergeable without waiting for foundation-test-15 to land. Every future `@foundation` and vicus room stops being
closed by its neighbours' state.

**Measure:**
- Number of goal records whose `test_unmeasured` contains "не дійшов прогін". Today 9; target 0.
- Rooms where `test_green` is False and every failing id is in an untouched file. Target 0 after the base re-check.
- Share of review-ok rooms that reach `merge_ok`.

### P3. A fix round counts only when it ran (fixes D: 4 rooms)

`review/reviewer.py` `auto_fix_round` bumps the round budget (`_fixbudget.bump`) as soon as the hand-off is sent. The
measured heirs:
- e32cb818 and ac432687 were created paused, made 1 call (rejected by the hook), and stayed paused for 13 h and 10 h
  holding the project slot. `room-outcome-audit` cannot resume the parent ("409 ... already on it (paused)").
- bd92c10d ran 300 calls on the strong lane without a commit.

Proposed:
1. After the hand-off, a watchdog (in `follow_reviewers` / `room-outcome-audit`) checks the heir within N minutes. If it is
   paused or idle with no LLM call, resume it once. If it is still not running, release it, give the project slot back,
   and **refund** the round.
2. When the next review lands, a round whose branch head did not move is marked `no_commit`: the round does not count
   toward `AUTO_FIX_ROUNDS_MAX`, and its repeated findings do not count as repeats (`mark_repeats`). The rig retries once
   on the next ladder rung and only then shows the owner card.
3. Exempt the `safe-code-changes` pre-tool hook for profiles that carry no skills (reviewer) and for the first command of a
   heir that only reads (`git log` / `git status` / `cat`).

**Expected effect:** pf-03 and vicus-settings-59 get the fix rounds they were charged for. "Repeated findings → out of
rounds" stops being produced by rounds that never ran.

**Measure:**
- Per day, fix rounds with `fix_rounds_history` entries whose heir made fewer than 5 LLM calls, or whose head did not move.
  Today at least 3 (e32cb818, ac432687, bd92c10d); target 0 counted.
- Average age of `paused` heirs holding a project slot (the `rig-stale-holds` line `paused_room ... handed_over=False`).

### Not proposed now

- **E (author capability, 9 rooms):** the reviews were right. Better authors (ladder, lane rating) are a separate track. Two
  measured gate defects feed E and are worth their own task files:
  - a check that reads green on a missing test file (daa18ab8);
  - the static `lead` reviewer approving a head whose run is unmeasured (7d26621a, 4 times). The brief could say "the run
    is NOT measured - do not approve on the diff alone" instead of "no run recorded".
- **F (1 room):** a stale approval with no re-review after the branch moved (4f10b259). This is already handled by
  `drop_stale_approval`; check why no reviewer was started for f155f2eb.

## How this was measured (repeatable, read-only)

- Rooms: on 109, `curl -s -H "X-Panel-Token: $(cat /var/lib/review-server/panel-token)" http://127.0.0.1:8099/api/dash/rooms`.
- Goal records: `docker exec -i oh-telegram python3 -` with `rigcore.records.iter_goals()`. Keys matching
  chat|topic|thread|token were dropped before anything was printed. Fields used: `review_rounds_history`,
  `fix_rounds_history`, `round_snapshots`, `test_unmeasured`, `test_vs_base`, `check_*`, `merge_why`.
- Reviewer and heir events: `/root/.openhands-canvas/agent-canvas/conversations/<cid>/events/`, ACT and OBS pairs.
- Tree removals: `journalctl -u rig-worktree-gc --since -30h`. Admission and slot: `rig-autodispatch` and
  `room-outcome-audit`. Base cache: `/data/base-failures.json` in `oh-telegram`.
- Diff sizes: in `/opt/data/cloud/mega/Domains/components/pie-js`, `git diff future...<branch> | wc -c` and
  `git diff future...<branch> -- examples | wc -c`.
