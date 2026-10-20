---
id: rig-prompts-2026-10-04-the-worker-texts-keep-five-loose-rules
project: free-llm
source: independent-review
severity: minor
depends_on:
  - rig-prompts-2026-10-04-fix-texts-order-git-writes-the-hook-refuses
evidence:
  - "Workspace skill rule 28 (oh-skills/01-workspace.md.tmpl:46) tells the room to size the task and write stage
    files itself. split.py now splits large tasks before dispatch. A stage file a room writes is a new task file
    that rig-autodispatch dispatches."
  - "Rule 46: 'If you have `submit_task_outcome_v1`, call it once'. Every worker room has it
    (review-server:6094); the 'if' invites skipping it, and `submit_task_outcome_v1` is optional for merging
    (policy.py:238 per the 10-03 review)."
  - "Three language rules in one worker prefix: skill rule 47 ('the language of the request'; the brief is
    English), the worker suffix's clause (worker-suffix.md plus a 47-word uk clause, 594 chars live), and the
    brief's `LANGUAGE: notes in uk` (review-server:4132-4144)."
  - "WORKER_BRIEF line 3982: 'FILES: <files>. Note anything else in the task file; do not edit it.' Read as one
    sentence, 'it' is the task file, yet STEPS 1-2 order notes into the task file."
  - "rig-skills-2026-10-03-the-workspace-skill-and-brief-are-essays and
    rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window say 'built and tested, not installed', but
    the live skill, review-server, profiles and suffixes on 109 have the repo's md5 (01-workspace.md de9d684a,
    review-server 15fee1f9)."
acceptance: "(1) The rendered skill has no rule about writing stage files, rule 46 has no 'if', and only the
  brief carries a language rule (tier-1 test over the template, the suffix and a rendered brief); (2) the FILES
  line reads as in docs/research/2026-10-04-model-instructions-by-role.md R1 (test); (3) the two 10-03 tasks'
  Status sections say installed, with the date and md5s, and give the date from which their acceptance counts
  rooms."
generated_by: independent-review
proposed_on: 2026-10-04
---

# The worker texts keep five loose rules

## Why

These are small. Each still makes a weak model choose between two readings, or do the splitter's job.

## Stages (one slice)

- **Skill** (`docs/research/2026-10-04-model-instructions-by-role.md` R2): delete rule 28, drop the "if" in rule 46, delete rule 47. Re-run `oh-workspace-skill`.
- **Suffix** (R3): the operator line only. Re-run `canvas-worker-profiles`.
- **Brief** (R1): the FILES line.
- **Records.** Correct the Status of the two 10-03 tasks named in evidence. They are installed, so their acceptance windows have started.

## Out of scope

- The plan path (rules 38-39): `rig-prompts-2026-10-04-fix-texts-order-git-writes-the-hook-refuses`.
- Rule 17 and DONE WHEN: `rig-prompts-2026-10-04-done-when-names-a-check-the-room-cannot-run`.

## Outcome (2026-10-04): built and tested, not installed

Moved to `done/` on the owner's instruction; acceptance (1)-(3) are met (tests and the two Status sections).

**What changed.**
- Skill (R2): the stage-file rules (old 28-29) are gone; rule 46 is "Call `submit_task_outcome_v2` once, as your
  last action"; the language rule (old 47) is gone; rule 37 is the plan path; rule 41 says how to undo a file;
  rule 44 runs the DONE WHEN calls. 46 rules, 935 words (was 47 rules, 983 words).
- Suffix (R3): the operator line only, 20 words (was 46 plus the 47-word `uk` clause live). The brief's
  `LANGUAGE:` line is the one language rule.
- Brief (R1): "FILES you may change: ... Need another file? Write its path and why under `## Out of scope` in
  the task file. Leave that file alone." The rule "Anything else worth fixing becomes a new task file" is gone
  for the same reason as the stage files: a room-written task file is dispatched. Fixed text 151 words (was 156);
  the test task with a 33-word acceptance renders at <= 300 words with the `uk` language line.
- Records: the Status sections of `rig-skills-2026-10-03-the-workspace-skill-and-brief-are-essays` and
  `rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window` now say installed on 2026-10-03
  22:00-22:23 UTC, with the live md5s, and that their acceptance counts rooms dispatched after 22:23 UTC.

**Tests:** `tests/test_worker_texts_keep_no_loose_rules.py` (4): no stage rule and no "If you have", one
language rule (the brief's), the FILES line, the plan and undo rules. Pre-fix code: 4 of 4 fail.
