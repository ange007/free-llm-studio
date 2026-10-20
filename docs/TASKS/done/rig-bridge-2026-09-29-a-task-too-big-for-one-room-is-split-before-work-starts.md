---
id: rig-bridge-2026-09-29-a-task-too-big-for-one-room-is-split-before-work-starts
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-09-29: 'maybe the split into subtasks should be a rule for the model that plans, right at
    the start of work on a task'."
  - "Today there is no planning phase. The implementing model (nvidia_nim/openai/gpt-oss-20b in every
    stuck room of 2026-09-29) follows devtools-stacks/oh-skills/01-workspace.md.tmpl:143 'A plan is a
    file with checkboxes': it writes PLAN.md and starts on everything. No rule says 'too big: split'."
  - "Cost of splitting late: pie-js-15 ended 'partial' after 3 review rounds and 2 fix rounds; pie-js-12
    took 5 review rounds, 3 fix rounds and an escalation. Both were split into stages by hand on
    2026-09-29."
  - "Owner rule, 2026-09-29: each stage must stay within finished functionality - merged alone, it leaves
    everything working, and its own piece works. An API or module that is not wired in yet is fine if it
    is additive, isolated, tested and breaks nothing. A stage that works only once N other stages land
    is not allowed."
acceptance: "(1) the room skill carries a sizing rule: before code, if the task needs more than ~3 files, more
  than one package, or has independent acceptance items, the room writes stage task files (<id>-sN, with
  depends_on, severity from critical|major|minor, one checkable acceptance each), does stage 1 only, and
  says so in its closing note; (2) before dispatch, rig-autodispatch estimates size from the task file
  (acceptance items, files and packages named in evidence, words); above the threshold it runs ONE planning
  completion on the `plan` lane (plan-paid when the budget allows), which writes the stages, commits them
  the safe way (integration worktree plus ff-only), and dispatches stage 1 instead of the umbrella; every stage (from the room or the planner) states in its acceptance that after this stage alone build, typecheck and tests are green and no existing behaviour changes beyond the stated one (a not-yet-wired API is allowed only if additive and tested), and the planner rejects and redoes a split that violates this;
  (3) tests for the estimator and the planner's output schema; (4) proven live on the next oversized task."
generated_by: owner
proposed_on: 2026-09-29
---

# A task too big for one room is split before work starts

Related:
- rig-bridge-2026-09-29-a-fix-that-failed-once-goes-to-a-smarter-model covers the later half: split
  after partial attempts, and a stronger model for the fixes.
- The manual split of pie-js-12/15/17 on 2026-09-29 is the template for the planner's output.

## Status 2026-09-29 (owner re-scope)

**Part (1) landed**: the sizing rule and the "every stage is a finished, working slice" rule are in
`devtools-stacks/oh-skills/01-workspace.md.tmpl` (new section "A task too big for one room is split
before code, not after", right after "A plan is a file with checkboxes"), rendered live into
`/root/.openhands-canvas/skills/01-workspace.md` on 109 via `oh-workspace-skill` (confirmed: the
rendered file grew from 25529 to 27637 bytes, the pre-change version kept at `.bak-wsgen`). Tests:
`tests/test_workspace_skill_sizing_rule.py` (7 cases). Deployed via
`rig/.a-task-too-big-for-one-room-is-split-before-code.py`.

**Parts (2)-(4) deferred**: the pre-dispatch size estimator in `rig-autodispatch` and the one
planning completion on the `plan` lane that writes stage files are NOT done in this pass - the owner's
own priority call, 2026-09-29: a refactor of `bridge.py`/`review-server` into modules
(`rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app`) is the top priority right
now and needs those files free. This task stays in `proposed/`, not `done/`, until the estimator and
planner land - do that work in its own module, after the refactor, rather than adding more to the
files it is trying to shrink.

## Outcome (rig, 2026-10-04)

Parts 2-4 built on branch `worktree-agent-a53900a741aab6c1f` (not yet installed): `rigcore/split.py`, one call site
(`pick_after_split`) in `rig-autodispatch`.

- Large = more than 3 source files named, a `size:`/`split:` marker, or an earlier room ended context-exhausted / big-file /
  max-iterations (room-failures.jsonl). A stage-less large task is planned by ONE completion on `strong` over context a script
  gathered (`gather_context`); one redo if the rules refuse it.
- Rules: 2-8 stages; <=3 files each; every `files` entry exists, a new file sits at most two new directories under a real one;
  the check passes `checkplan.plausible` for the project and tests the stage's own file; 1-6 short steps; an acceptance.
  A named file left out becomes a note in stage 1. Any doubt -> parent `blocked_on: wants a split by a person: <why>`.
- Stage files (`<parent>-s<N>-<slug>`, `parent:`, `depends_on:`, `files:`, `check:`, `steps:`) and the parent's
  `blocked_on: split into ...` go to the working branch as ONE commit via a scratch worktree + `merge --ff-only`.
  `worker_brief()` prints the stage as the room's brief. The plan is saved as `plans/<task>.plan.json` (same record a scout
  writes). Panel (`relLine`) and Telegram (`rig-notify`) show split / person.
- Dry run: `rig-autodispatch --split-dry <project> <task>`; scheduler dry mode only says it would split.
- Live dry runs (strong lane): vicus-settings-59 gave a sound plan, refused by the rules twice for real reasons (new test
  directory; 4 files in a stage; a check testing a file outside the stage). Rules relaxed for the first, redo added for the
  second. pie-js-04 got only gateway timeouts (408, then a closed connection) - the strong lane is slow and flaky.
- Tests: `tests/test_task_split.py`; full tier 1 on 109: 1983 passed; all 95 new tests fail on origin/main.
- Not proven: a live split that was committed and then dispatched as stage 1 (nothing installed).
