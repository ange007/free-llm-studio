---
id: rig-dispatch-2026-10-23-plain-evidence-paths-count-as-an-unknown-overlap
project: free-llm
source: measurement
severity: major
status: done
resolved_on: 2026-10-23
outcome: "evidence_paths reads task paths with taskready.named_paths (plain path:line and backticked); EVIDENCE_PATH_RE deleted; 3 tests added, narrow run 42 passed. SHIP PENDING."
depends_on: []
evidence:
  - "devtools-stacks/rig-core/rigcore/common/taskfile.py:309 `EVIDENCE_PATH_RE` finds only paths written in backticks; `evidence_paths` (taskfile.py:312) adds the `files:` list and nothing else"
  - "devtools-stacks/rig-core/rigcore/dispatcher/branches.py:146-149 holds a task as an unknown overlap when `evidence_paths` returns []"
  - "Queue on 2026-10-23 11:53 UTC: 17 vue-edit-form-inputs tasks held with `no evidence file path is named in its evidence or title - an unknown overlap counts as one while bbb2fe7b already work in components/vue-edit-form-inputs`"
  - "One of them, efi-a11y-control-attributes, names two source files of that project with line ranges (the dynamic-options composable, lines 24-26; the EditFormInputs component, lines 55-60) in its evidence as plain path-colon-lines text without backticks, and has no `files:` field; 20 of the 32 task files of that project have no `files:` field"
  - ".claude/skills/rig-task-writing/SKILL.md tells writers to cite evidence as `path:line` in plain text (its good example has no backticks), so tasks filed the taught way are invisible to the overlap check"
acceptance: "tests/test_split_stage_evidence_paths.py::test_plain_path_with_line_in_evidence_is_named fails before the change and passes after it (an evidence string `src/a/b.ts:24-26 sets x` gives `src/a/b.ts`; `0.5 of 3/4`, a URL, `and/or` and a model id such as `openai/Qwen3.8-27B` give nothing), and the rest of that test file and tests/test_project_parallel_dispatch.py stay green."
check: "python3 -m pytest -q tests/test_split_stage_evidence_paths.py tests/test_project_parallel_dispatch.py"
generated_by: agent
proposed_on: 2026-10-23
estimate_h: 2
files: devtools-stacks/rig-core/rigcore/common/taskfile.py, tests/test_split_stage_evidence_paths.py
---

# A plain path in a task's evidence counts for the overlap check

The overlap check lets a second room into a project only when the new task's files are known and disjoint from what the working
room changes. It learns the files from backticked evidence and the `files:` field (evidence 1-2). Tasks written as the task-writing
skill teaches, with plain `path:line` evidence (evidence 5), are read as "no files" and held for as long as any room works there:
17 of the vue-edit-form-inputs queue today (evidence 3-4).

## What changes

1. `tests/test_split_stage_evidence_paths.py`: add the test in the acceptance, and one asserting that a backticked path still counts.
2. `devtools-stacks/rig-core/rigcore/common/taskfile.py` `evidence_paths`: take the path tokens of each evidence string with the one path
   reader the readiness check already uses (`rigcore.common.taskready.named_paths`, which drops `:line`, refuses globs, fractions and URLs,
   and needs an extension or a known first directory) in addition to the backticked ones. Do not write a second path regex.

## How to verify

`python3 -m pytest -q tests/test_split_stage_evidence_paths.py tests/test_project_parallel_dispatch.py` on CT 109.

## Out of scope

The overlap rule itself (an unknown overlap still counts as one), the readiness check, editing the vue-edit-form-inputs task files.
