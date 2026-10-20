# Independent review of the orchestration-survey ideas, 2026-10-04

Reviewer with no earlier part in the survey. This was read-only:
- the code was read at `ff5cc0b` (archive: «research: survey of open-source agent orchestrators, top 8 ideas, 3…»);
- the primary sources were fetched on 2026-10-04;
- one live room record was read through rig-ops (`195f6664`).

Nothing was run or changed on any host.

Subject:
- `docs/research/2026-10-04-orchestration-projects-survey.md` (the "survey");
- its three task files in `docs/TASKS/proposed/`.

Measured reality used:
- OR = `2026-10-03-independent-orchestration-review.md`;
- WRN = `2026-10-04-why-review-never-approves.md`;
- SMS = `2026-10-05-small-models-on-concrete-stages.md`;
- the gateway no-stall review;
- commit `3690fd8` (archive: «fix: the rig bugs that kept reviews from ever approving a branch») (review-loop fixes);
- commit `d2753a9` (archive: «fix: a room that cannot hand its task over is not replaced every hour») with its task file `rig-bridge-2026-10-04-seven-php-foundation-rooms-in-eight-hours-wrote-no-code.md` (HOLD).

## The short version

The survey's research is mostly accurate at the source. Its mapping to the rig is weaker. Three of its "pains" were measured **before** fixes that have since landed, so the rig has not been re-measured on them:
- the review-loop numbers (OR §3, WRN) predate `3690fd8` (archive: «fix: the rig bugs that kept reviews from ever approving a branch»);
- the no-commit ladder is already fixed (`done/rig-bridge-2026-10-03-the-no-commit-guard-asks-for-a-forbidden-commit.md`, `checkpoint_commit` every 600 s);
- goal-watch's `save_row` and its second verdict consumer are already gone. `goal-watch.py` now writes only through `update_goal` and calls `land_reviewer_verdict`.

Since `3690fd8` (archive: «fix: the rig bugs that kept reviews from ever approving a branch»), the one stage room that went through review and a fix round **converged and merged**: `195f6664`, details under idea 1. That is the strongest single fact against the survey's top-ranked idea.

| # | Idea | Verdict |
|---|---|---|
| 1 | Fresh attempts selected by the check, instead of review fix rounds | **Build later, as a hybrid.** First re-measure fix rounds on stages after `3690fd8` (archive: «fix: the rig bugs that kept reviews from ever approving a branch»). Do not drop the review. |
| 2 | Observation masking instead of LLM condensation | **Build now, second.** The task file must change: N=5 is the value the source paper says breaks OpenHands. |
| 3 | Restart from a progress file instead of an heir | **Build now, third, reshaped.** At the ceiling the room *ends*, and the existing dispatch continues the task. Wait for git's checkout reason that `d2753a9` (archive: «fix: a room that cannot hand its task over is not replaced every hour») now records. |
| 4 | Localization shortlist and a 1k-token map in the brief | Build later, after stage rooms are measured on how many calls they spend searching. |
| 5 | Our own four-scenario stuck detector | **Drop as specified.** The SDK's StuckDetector already sets `stuck`, and the bridge already consumes it. Fold the "end as blocked" policy into idea 3. |
| 6 | Check must be red on base before dispatch | **Build now, first, but corrected.** As written it is wrong for the checks the scout and splitter actually write. |
| 7 | Short tool surface and lint-guarded edits | Later. Mostly the existing `canvas-worker-profiles` task. The lint guard is an experiment. |
| 8 | One durable record, one writer | **Drop.** The S part is already done (`update_goal`, atomic, locked). The L part is the existing step-18 task. |

**Build order:**
1. idea 6, corrected;
2. idea 2, with the acceptance fixed;
3. idea 3, reshaped.

Idea 1 waits for data.

## Claims checked at the primary source

| Claim in survey | Source check | Status |
|---|---|---|
| Agentless Table 4: majority 25.67%, +regression 27.00%, +reproduction 32.00% | arXiv 2407.01489 HTML, Table 4: 77 / 81 / 96 of 300 | **Verified.** But see "transfer" below: it is selection among **40** samples from GPT-4o. |
| Agentless 1 greedy = 80 fixes, 40 samples = 96 | Fig. 6: greedy 80, about 88 at 4 samples, 96 at 40; the union of all samples is 126 | Verified. |
| Agentless file-level localization 81.67 / 78.67 / 70.33 | Table 2 | Verified. |
| SWE-agent ablations (lint 18.0 vs 15.0, window 100/full/30, search, last 5 obs. 18.0 vs full 15.0) | arXiv 2405.15793 | **Verified.** One model (GPT-4 Turbo), SWE-bench Lite 300, single runs; a 3-point gap is 9 instances. |
| SWE-agent edit recovery 90.5% → 57.2% after one failed edit | same | Verified. It is a correlation about edits, not evidence for a stuck detector (idea 5 uses it that way). |
| SWE-agent `RetryAgent`, `ChooserRetryLoop`, `ScoreRetryLoop`, autosubmit | swe-agent.com reference | Verified. **Note:** `ScoreRetryLoop` scores attempts with a *reviewer model*. SWE-agent's own design combines fresh attempts with a review; it does not replace review by tests. |
| JetBrains "Complexity Trap": masking halves cost and matches summarisation | arXiv 2508.21433 abstract and HTML | Verified for the headline. **Missing from the survey:** (a) the masking window is **M=10** turns for SWE-agent; (b) on OpenHands, "if we simply re-use the optimal value from SWE-agent, Observation Masking performance degrades drastically", and it needed **M=58**; (c) on **Qwen3-32B**, the model closest to our free lanes, masking solved **15.0%** against raw 17.0% and summary 16.0%. On Qwen3-32B-thinking it was 24.6 / 23.0 / 24.8. (d) Summarisation made trajectories about 15% longer on two models. |
| OpenHands condenser blog 54% vs 53% | not re-fetched | Secondary as far as this review goes. |
| SDK `CondenserBase.condense(view, agent_llm) -> View \| Condensation`, views read-only | `software-agent-sdk/.../condenser/base.py` on main | Verified on `main`. **The SDK has no masking condenser** (only LLMSummarizing, NoOp, Pipeline, plus a RollingCondenser base). The canvas pins SDK **1.49.3** (`obs-cap.py` header), which was not checked. |
| Trae Agent 75.2% Verified | arXiv 2507.23370 abstract | Verified. "62.8 → 68.2" and "dropped majority voting as samples grew" are **not** in the abstract: still secondary. |
| Kimi-Dev 48.0% → 60.4% (1×1 → 40×40), test must fail without and pass with the patch | arXiv 2509.23045 | Verified. **But** this is an RL training reward computed against the *ground-truth patch*, plus a 1,600-pair test-time search on a 72B model. The transferable part is "fail-to-pass", checked *after* a patch exists (see idea 6). |
| Anthropic long-running harness: `claude-progress.txt`, 200+ feature JSON, "unacceptable to remove or edit tests", fresh session reads `git log` | anthropic.com engineering post | Verified. **No quantitative results at all**, and the model is a frontier one (Opus 4.5). Treat it as a design pattern, not evidence. |
| Moatless 23%, AutoCodeRover costs, Roo discontinued, TaskWeaver archived, Ralph community merge conflicts | not checked | Secondary, as the survey says. |

**Refuted or corrected:**
1. Task 2's starting value "N=5 (SWE-agent's value)". The paper behind idea 2 says that porting SWE-agent's window to OpenHands "degrades drastically". OpenHands needed M=58 turns.
2. "Masking matches summarisation" does not hold for the small open model in that paper. Qwen3-32B: masking 15.0% against summary 16.0% and raw 17.0%. The cost halving does hold.
3. Idea 1's "selection by tests beats review prose (Agentless Table 4)". Table 4 compares voting with test filters among 40 samples. It has no review arm. SWE-agent's retry loop uses a reviewer model to score.
4. Idea 6's "Kimi-Dev rewards a test only when it fails without the patch". True, but it is a post-patch, ground-truth check. It is not a pre-dispatch run, and the survey maps it to a pre-dispatch run.
5. Survey "Deletes" lists that are already gone or already fixed:
   - goal-watch's second verdict consumer and `save_row` (idea 1, idea 8);
   - the no-commit ladder "stopping rooms for not committing" (idea 3). The guard now counts a dirty tree, and `checkpoint_commit` exists;
   - task 1 `depends_on` `rig-review-2026-10-04-hygiene-and-review-share-one-fix-budget`, which `3690fd8` (archive: «fix: the rig bugs that kept reviews from ever approving a branch») implemented (`rigcore/common/fixbudget.py`). That task file is stale and should move to done.
6. Idea 1's acceptance (1): "a lane whose **served** model differs". It cannot be enforced:
   - LiteLLM picks a deployment per request (OR §2: median 3 served models per room);
   - SMS found no lane can be pinned after the first message (`switch_and_verify` False). Only `first_rung_lane()` before dispatch is a working seam.

## Per idea

### Idea 1: fresh attempts selected by the check

**Does the evidence transfer?**
- The selection gains come from many candidates: 40 in Agentless, 40×40 in Kimi-Dev. Agentless's own curve from 1 to 4 samples is 80 → about 88. With N=2 the expected gain is a fraction of that, and it is bought with a full second room.
- The second sample only helps when the two attempts differ. On our lanes they often will not: OR §2 found the same chain head on every rung, and NIM's nemotron is the fallback everywhere.
- No source measures "drop the review". SWE-agent keeps a reviewer.

**Measured pain.**
- OR §3 (66% reject, 0 of 39 merged) is from whole tasks: 622-word median, nemotron authors, an unrated xs reviewer. That is before stages and before `3690fd8` (archive: «fix: the rig bugs that kept reviews from ever approving a branch»).
- WRN attributes 8 of 13 non-convergences to rig bugs that `3690fd8` (archive: «fix: the rig bugs that kept reviews from ever approving a branch») fixed:
  - two-dot diffs;
  - a lane switch that killed the round;
  - the shared counter;
  - broken trees;
  - the regression scope;
  - the reviewer watchdog.
- **Post-fix evidence on a stage, `195f6664` (vicus-prod-47-s2, 4 files / 75 lines):**
  - the `check:`, a lang-parity test, was green;
  - review round 1 (gemini-3.8-flash) found a real, line-anchored blocker the check could not see: the toast key is missing from the SPA store `locales/*.json`, and the test only covers `panel.php`;
  - fix round 1 ran in the same room;
  - review round 2 (glm-5.3) returned ok;
  - the stage was auto-merged at 13:42 UTC, after 117 calls and 2 review rounds.
- Under idea 1 as written, this stage would have been:
  - merged broken ("a green check whose diff stays inside `files:` is not blocked by a review verdict"; the finding *was* anchored, so the hybrid below keeps it);
  - or redone from base by a second room, which costs another 33-61 calls (SMS rows 9-11) to redo 75 correct lines and add one key.

**Cost.**
- Lanes: up to 2× calls per stage, on the lanes that are the bottleneck.
- Code:
  - removes about 180 lines from `reviewer.py`: `review_fix_note` 805-833, `auto_fix_round` 843-920, `escalate_implementer` 948-1017;
  - removes about 260 lines from `rounds.py`: `round_regression_check` and the `worse_reasons`/`scope_paths`/snapshot helpers, 103-391;
  - `fixbudget.py`, 68 lines added today, would partly go;
  - adds `attempts.py` plus selection, recording and panel display, about 150-250 lines.
- Net deletion is real but smaller than the survey's list, because two of its items are already gone.

**Verdict: build later.** The trigger: two weeks of stage rooms after `3690fd8` (archive: «fix: the rig bugs that kept reviews from ever approving a branch») show fix rounds failing to converge, measured as "review `changes` followed by `ok` within 2 rounds" on stages. Then build the hybrid below, not the survey's version.

**Minimal hybrid (if needed).**
- Red `check:` → the room's conversation is the suspect, so start a **fresh attempt** from the stage base. The brief is the stage file plus the check excerpt (`check_fix_note` already builds it). Choose the next first-rung lane by `first_rung_lane` before dispatch, and *record* the served models rather than requiring them to differ.
- Green `check:` + `changes` with at least one line-anchored blocker or major → **one** fix pass, in a fresh room cut from **attempt 1's head**, not base. The brief is the stage file plus at most 5 anchored findings. This uses the same "start a room from a ref" call as idea 3, so the fix does not live in a polluted conversation, and the `195f6664`-type catch is kept.
- Then **one** re-review of the new head. The second verdict is final: `ok` → merge gate; `changes` → needs a person, or back to the splitter. There is never a third round. A review with no anchored blocker or major does not block a green check.
- What this deletes: the in-room fix goal (`auto_fix_round`'s `send_goal` path), `escalate_implementer`'s lane-name ladder, and `round_regression_check`. There is no in-room round to regress, so the head of the fix room is judged by the check.

### Idea 2: observation masking

**Does the evidence transfer?**
- The cost halving is consistent across five configurations, including Qwen3-32B and Gemini 2.5 Flash, which are close to our lanes.
- The quality claim is not: Qwen3-32B lost 1-2 points.
- The window is scaffold-specific. OpenHands needed M=58, not 5 or 10.

**Measured pain.**
- OR §4: median 3.5 condensations per room, max 43; "context exhausted" was 21 of 71 failed rooms.
- WRN §9: the call-burn cycle, condense → re-read → dedupe refusals (122, 76 and 35 in three rooms).
- Each condensation is a `plan`-lane call on the lanes that 429 (SMS: flash-lite out of quota from 04:30 to 07:00).

**Cost.**
- Lanes: negative. Condensation calls disappear, and every call carries fewer tokens, which helps TPM-type 429s.
- Code:
  - adds a condenser class of about 60-100 lines, loaded into the PyInstaller agent-server through the existing `--import-modules` seam (`/opt/rig-tools`, `agent-canvas/compose.yaml`);
  - the profile's `condenser.kind` is set by `canvas-agent-profiles`/`canvas-worker-profiles`;
  - deletes `dedupe-reads.py` (194 lines) and its registration. This deletion is *required*: once old reads are masked, a re-read is legitimate, and the hook would refuse it;
  - deletes the obs-cap-guard pilot flag (pilot only). `obs-cap.py` stays, because masking does not shrink the *latest* observations.
- `condense_for_new_task` serves the Telegram chat path. Delete it only if the chat path no longer needs a forced condense; a masking condenser does not answer `/condense`.

**Risk the task file misses (my inference, unmeasured).** A sliding mask rewrites earlier messages on every turn, which breaks provider prompt caching from the mask boundary on. `195f6664` read 1.74 M of 2.75 M prompt tokens from cache. Advance the mask in chunks (for example every 10 turns) so the prefix stays stable between jumps.

**Lower risk than the survey feared.** A condenser that returns a new `View` changes only what is sent to the LLM. It persists nothing, unlike a `Condensation`, which forgets events. So the `bridge.py:2640` "lost tool result" failure cannot come from masking, as long as each stubbed observation keeps its event and `tool_call_id`.

**Verdict: build now (second),** with the acceptance changes below.

### Idea 3: restart from a progress file instead of an heir

**Does the evidence transfer?** The Anthropic and Ralph patterns carry no numbers. The mechanism argument is sound, though: an heir is "create a room, then move it onto a branch", and that second step is what fails.

**Measured pain (HOLD).**
- Seven heirs of `70993e8b` in eight hours, none of which got onto the task branch.
- `d2753a9` (archive: «fix: a room that cannot hand its task over is not replaced every hour») stops the hourly burn, but the checkout failure itself is still unexplained. Git's own words are only now being recorded.
- WRN's broken-tree rooms (030c6e08, 262ab040) were heirs.
- SMS shows that stage rooms finish in 10-60 calls, so the ceiling hand-over mostly fires for **unsplit** tasks (pf-03 had 2,000+ events).

**Cost.**
- Lanes: neutral. An heir also re-pays the prefix.
- Code: `handover.py` is 980 lines. The following could go: `_hand_over` (555-769, about 215 lines), `clean_round` and its note/patch helpers (874-979), `abandon_heir`/`_burn`/`_drop_heir`/`_restore_claims` (327-395), `handover_hold.py` (62 lines, added today), and the heir half of `roomburn.py`. That is about 400 lines, which meets task 3's own bar.

**What the survey gets wrong.**
- Its first acceptance item, the checkpoint commit, already exists: `rigcore.git.checkpoint_commit` and the room-progress guard.
- The "same function that dispatches a stage" already continues a task branch in a fresh worktree:
  - `review-server: dispatch_task` → `continue_task_branch`;
  - or it starts from `redispatch_base()` (`refs/rig/best/<cid>` or the working branch).
- So the minimal design is not new code. It is:
  1. at the ceiling, or on SDK `stuck` (idea 5), the bridge **ends** the room (`partial`, checkpoint committed, tree released);
  2. the existing dispatch path picks the task up again;
  3. `_hand_over` is deleted.
- The one-branch-per-task owner rule is kept, because dispatch continues the same branch.

**Verdict: build now (third),** reshaped.
- Precondition: read the first recorded `handover_fails[].why`.
- If it is "branch already checked out in another worktree", the dispatch path, which releases the tree first, is the fix.
- If it is something else (for example the canvas's 40 s tag-write timeout), dispatch will hit the same wall, and that has to be fixed first.

### Idea 4: localization first (`read:` spans and a map)

**Evidence.** Agentless and SWE-agent localization numbers are verified, but they come from GPT-4o/GPT-4 Turbo on Python issue repair.

**Measured pain.** WRN c262813d (233 `view` calls) was a 999-call **whole-task** room. No stage room in SMS was measured for search share.

**Cost.** Zero extra calls; the scout already makes its one completion. About 50 lines in scout/brief.

**Deletes.** Little: some brief prose.

**Verdict: later.** Do it after one measurement of how many calls stage rooms spend before their first edit. If that is under 20%, drop it.

### Idea 5: own stuck detector

**Evidence.** The SDK's `stuck_detector.py` is real. The canvas already runs it: the conversation status `stuck` is its output (SMS row 13: "canvas stuck detector"). The bridge already branches on it:
- `bridge.py:3960-4002` ("Агент стоїть — виявлено цикл");
- `reviewer_watchdog` handles it since `3690fd8` (archive: «fix: the rig bugs that kept reviews from ever approving a branch»).

**Cost.** A `rigcore/stuck.py` would be a second detector beside the SDK's, which goes against "one source of truth".

**Verdict: drop as specified.** The useful part is policy: on SDK `stuck`, nudge once (the existing `stuck_nudges` already names the repeated command), then end the room as `blocked` and let idea 3's path continue it. Delete `refusal_streak_recover`/`_refusal_guard_state` only after measuring that the hook-refusal streaks show up as SDK `stuck`. They may not: a refusal is an observation with an error, and the SDK's "same action erroring" scenario should catch it, but this is unverified.

### Idea 6: check red on base before dispatch

**How checks are written today:**
- the scout (`scout.py` SYSTEM, 219-222) and the splitter (`split.py` SYSTEM, 147-150) **require** "the check's spec file must be one of `files` or `new_files`";
- `validate` enforces it (`scout.py:333-340`, `split.py:273-281`);
- `checkplan.plausible` says outright that it "does not need the test to exist (a stage's own new test is red on base on purpose)".

**Consequences of that rule:**
- **Most stage checks name a test the stage itself writes.** On base that file does not exist, so the run is "No test files found" or phpunit "cannot open file". Under the survey's rule that is *unmeasurable → needs a person* for most stages. If instead it counts as "red", it proves nothing: the worker writes the test, and nothing stops a vacuous one.
- **Later stages measured by a stage-0 test** (`split.py:697`: the last stage takes stage 0's check) name an *existing* test. Red-on-base is meaningful there, and green-on-base means "already done or vacuous".
- **`npm test` / `npm run build|typecheck|lint`** are allowed and are green on base by nature. These are regression guards, not proofs. The survey's rule would bounce every one of them. That is right for their use as a stage's only check, wrong as a blanket rule.
- **Measurability is the measured blocker.** SMS row 12 (pie-js check `unmeasured`: sk-run refused `unit` on a component, now fixed in `b4d6ac8` (archive: «fix: a component's check is measured, one project limit for every…»)) and the brief's observation that recent merges came from "removing unmeasurable checks" both point at measurability.

**Corrected idea 6:**
1. **Before dispatch (per project, cached by base sha):** prove the check's *runner* can be measured in a scratch tree at base. Run the check if all its spec files exist; otherwise run the runner on one existing test. A runner refusal or crash → the task is held with the reason, before a room is spent on it.
2. **Before dispatch (per stage):**
   - a check whose spec files all exist must be **red** on base, and green → back to the splitter as "already done or vacuous";
   - a check with no spec file (bare `npm test`, build) is rejected as a stage's only check by `split.validate`.
3. **After an attempt, in the gate (this is the Kimi-Dev / SWE-bench FAIL_TO_PASS that actually transfers):** for a stage that *created* its spec, run the check once on base source plus the head's spec files only. It must be red with a test report (`tests_reported`), or the green is recorded as "the test does not test the change" and `check_gate` refuses.

**Cost.**
- Lanes: zero model calls; ServerKit runs only, 2-3 per stage on the app host.
- Code: about 100-150 lines in `gate/check.py` plus a call from scout/split. It needs a scratch worktree at base, because the gate refuses to run without a tree (`check.py:295-296`).
- This is S-M, not S.

**Deletes.**
- Nothing large.
- It removes classes of rooms: those dispatched onto unmeasurable checks, "done" on vacuous tests, and the `rig-gate-...-never-measured` follow-ups.

**Verdict: build now, first.** It is the only idea that attacks the measured merge blocker, and it costs no lane capacity.

### Idea 7: short tool surface and lint-guarded edits

**Evidence.**
- mini-SWE-agent's ">74%" is a frontier-model number.
- SWE-agent's lint result: +3 points on one model.
- Aider's edit-format result does not transfer (the survey says so itself).

**Measured pain.** The 45-59k prefix (OR §4) is real. The worker-profile cut is already in progress (`canvas-worker-profiles`, task `rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window`, still proposed).

**Lint guard.** A `pre_tool_use` hook can refuse an edit by simulating it on a copy and parsing the result. That is about 80 lines and a new hook, and it is unmeasured for our models.

**Verdict: later.** Finish the existing prefix task. The lint guard is an SMS-harness experiment.

### Idea 8: one durable record

**Status.**
- `goal-watch.put()` writes through `records.update_goal`, which is locked and atomic.
- `save_row` is gone.
- Only `/tmp/goal-watch.lock`, the process lock, remains.

**Verdict: drop.** The remainder is the existing step-18 task.

## The first three to build, and acceptance changes

### 1. Idea 6, corrected: "a check is measurable before dispatch and proves the change after it"

This has no task file. File one, `rig-gate-2026-10-04-a-check-is-measurable-before-dispatch-and-fail-to-pass-after`, with this acceptance:

1. Before a task or stage is dispatched, the rig runs its `check:` (or the runner on one existing test, when the check's spec does not exist yet) in a scratch tree at the dispatch base. The result is recorded in the plan record as `check_base: red|green|unmeasured` with the line.
2. `unmeasured` holds the task with the reason on the panel; no room is opened.
3. A check whose spec files all exist on base and is green there is sent back to the splitter as "already done or vacuous".
4. `split.validate` and `scout.validate` reject a stage whose only check names no spec (bare `npm test` / `npm run build`).
5. After a head's check is green, for a stage that created its spec file, the gate runs the check once on base source plus the head's spec files. It must be red with a test report, else `check_gate` refuses with "the test does not test the change".
6. No model call is added (spend log unchanged per stage).
7. Proof in a 109/105 slot: one stage whose test passes on base is refused, and one with a real fail-to-pass test merges.

### 2. Idea 2: `rig-canvas-2026-10-04-mask-old-observations-instead-of-summarising-them`

Change the acceptance:

- **(1)** Replace "N=5 to start" with:
  - "the window is in `rig.conf`, measured in agent turns, starting at the paper's OpenHands value (M≈58 turns) and tuned down only on measurement";
  - "the mask advances in chunks of at least 10 turns, so the cached prefix is stable between advances".
- **(2)** Replace the pairing test with: "the condenser returns a `View`, never a `Condensation`; every masked observation keeps its event and `tool_call_id`, and only its content becomes a stub (tool, path or command, size, how to re-read a range); a test in a 109/105 slot runs an unpaired-call history through it with no KeyError".
- **(4)** Add "cache-read share per room does not fall by more than 10 points" and "check-green rate on the 6 stage rooms is not lower". The paper's small model lost 1-2 points, so quality must be measured, not assumed.
- **(5)** Keep the `dedupe-reads.py` deletion as mandatory. Add "the deletion ships in the same install as the condenser": the two conflict.
- **(6)** Keep the "verify first" item, and pin it to **SDK 1.49.3** as deployed. Add: "the condenser kind loads in the PyInstaller agent-server through `/opt/rig-tools` `--import-modules`, and the canvas accepts the profile's `condenser.kind`; if either refuses, report and stop".

### 3. Idea 3: `rig-bridge-2026-10-04-a-room-restarts-from-a-progress-file-not-an-heir`

Change the acceptance:

- **(1)** Delete the checkpoint-commit and no-commit-ladder part; it is done (`checkpoint_commit`, room-progress guard). Replace it with: "at the ceiling, or on canvas `stuck` after one nudge, the bridge ends the room as `partial` with a checkpoint commit and writes `<task>.progress.md` (plan items, last check output, `git log --oneline base...HEAD`)".
- **(2)** Replace "dispatched by the same function that dispatches a stage" with: "continued by the existing panel dispatch (`dispatch_task` → `continue_task_branch` / `redispatch_base`), one branch per task, with the progress file appended to the stage brief; no new dispatch code".
- **Add a precondition (0):** "before any code, read the recorded `handover_fails[].why` from `d2753a9` (archive: «fix: a room that cannot hand its task over is not replaced every hour»); if the checkout failure is not 'branch checked out elsewhere', state the real cause and show that the dispatch path does not share it".
- **(4)** Keep "≥400 lines out of `handover.py`". Add `handover_hold.py` and the heir half of `roomburn.py` to the list to delete, since the hold has no job once there are no heirs.
- **Drop** `depends_on` idea 1. Idea 3 is independent and is the base idea 1's hybrid will reuse.

### Task 1 (idea 1), until it is built

Change the acceptance:
- add a precondition: "measured on ≥10 stage rooms after `3690fd8` (archive: «fix: the rig bugs that kept reviews from ever approving a branch»): share of review `changes` that reach `ok` within 2 rounds; build only if it is under 50%";
- replace (1)-(4) with the hybrid above;
- drop "served model differs" in favour of "first-rung lane differs, served models recorded";
- remove the `depends_on` on the shared-budget task, and move that task to done (`3690fd8` (archive: «fix: the rig bugs that kept reviews from ever approving a branch»), `fixbudget.py`).

## Limits

- Live data: one room record (`195f6664`). The post-`3690fd8` (archive: «fix: the rig bugs that kept reviews from ever approving a branch») merge and convergence rate is otherwise unmeasured, and that is the main gap behind idea 1.
- SDK 1.49.3 was not inspected. The `View` and event-replacement behaviour was read on `main`.
- The OpenHands condenser blog, Trae's 62.8 → 68.2, Moatless, AutoCodeRover and the Ralph claims were not re-checked.
- Line counts are from `wc -l` and function boundaries at `ff5cc0b` (archive: «research: survey of open-source agent orchestrators, top 8 ideas, 3…»), not from a trial deletion.
