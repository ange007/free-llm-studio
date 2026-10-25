---
id: rig-prompts-2026-10-14-the-room-brief-asks-stage-0-for-a-green-check
project: free-llm-studio
source: operator-audit
severity: major
depends_on: []
evidence:
  - "Role contracts (docs/research/2026-10-14-role-contracts.md, branch rc-all) changed the gate, the splitter's
    prompt, the reviewer's brief and the arbiter's prompt. The room's own texts were not changed."
  - "common/prompts.py done_when() takes no `check_expect`. For a stage-0 room (`check_expect: runs`) it renders
    'DONE WHEN: these calls are green ... Nothing else counts as done.' review-server:4122 uses it for every
    worker brief. split.py:959 puts the opposite in the stage note: 'Its test is red ON PURPOSE ... Do not fix the
    code.' The room gets both. The reviewer's brief (review/brief.py STAGE0_DONE) already says red BY DESIGN."
  - "pie-js-30 (36 rounds over two rooms) and kontrl-e2e-61 s0 are the rooms where a stage-0 author edited code
    outside the test or worked on making the check pass."
  - "Option A (stage 0 carried into stage 1) gives stage 1 the stage-0 test in its branch. The stage-1 brief does
    not say that this test is the one it must turn green, or that the test must not be edited to pass."
  - "oh-subagents/{implementer_writes_tests,reviewer,planner}.md hold no stage-0 or scope rule. The room's
    in-room reviewer subagent can raise the same out-of-scope findings the outer reviewer now drops.
    Branch p1-prompt also edits these files, so this change must be made on top of it."
acceptance: "(1) The red-by-design wording is one constant, used by the room brief, the fix round and the reviewer's
  brief. done_when() takes `expect`: for `runs` it says the calls must RUN, and that the new test must load and fail
  by an assertion for the reason the acceptance names; it has no 'green'. A tier-1 test checks that no stage-0
  worker brief or fix round says 'green' about its check. (2) The stage-1 brief, under option A, names the carried
  stage-0 test as its check, and forbids weakening or deleting it; a test covers this. (3) The in-room
  reviewer.md and implementer_writes_tests.md carry the same two rules: scope = the task's files plus the diff,
  and stage 0 is red by design. These are made on top of p1-prompt. (4) Over the next 5 stage-0 rooms, 0 diffs
  touch files outside the test, measured from the merge records."
generated_by: operator-audit
---

The rig-side role contracts are written down in the gate, the splitter, the reviewer and the arbiter. The room's
own brief still has the old single rule, "make the check green". For stage 0 that rule is wrong, and for the
reviewer subagent inside a room the scope rule is missing. The fix is one shared text per contract, rendered
into every role's prompt, so that no two roles read different contracts.
