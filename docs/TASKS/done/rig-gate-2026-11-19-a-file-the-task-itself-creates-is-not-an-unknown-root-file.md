---
id: rig-gate-2026-11-19-a-file-the-task-itself-creates-is-not-an-unknown-root-file
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "Implemented by the deploy commit 565489a1 (2026-11-19), whose message did not name the task: gate/hygiene.py task_own_files and root_declared (files: and new_files:); tests/test_hygiene_task_own_files.py, tests/test_hygiene_root_declared_matcher.py. Closed by the 2026-11-21 triage."
source: review
severity: major
evidence:
  - "Room c05e2ddb (task vbb-10 stage s2, generate suppressions and switch lint) was refused at the merge gate with the hygiene finding 'unknown file at the root' (uk catalogue: gate.hygiene.kind_root_file, devtools-stacks/rig-core/rigcore/i18n/uk.json:294) for the eslint-suppressions file (a .json file), the stage's own deliverable: the stage file lists it in both files: and new_files: and its acceptance says the file records all current violations (grep -n suppressions on the stage file in the vue-block-builder docs/TASKS)."
  - "devtools-stacks/rig-core/rigcore/gate/hygiene.py:426-433 - an added file with no '/' in its path is a root_file finding unless it matches HYGIENE_ROOT_CONFIG_ALLOW (devtools-stacks/rig-core/rigcore/gate/hygiene.py:745-758) or is in task_named; task_named is built from HYGIENE_TASK_AWARE, which is the single name of the project map file (devtools-stacks/rig-core/rigcore/git.py:1801), matched only against the room's title and objective (devtools-stacks/rig-core/rigcore/git.py:290-297)."
  - "devtools-stacks/rig-core/rigcore/gate/hygiene.py:745-758 - the allow list has .eslintrc*, *.config.js and the like, but no eslint suppressions file; the task's own new_files: is never consulted."
  - "Not verified: that this exact finding string is what the merge card showed (the card text was read from the room review, not from the live card)."
acceptance: "tests/test_hygiene_task_files_are_not_root_files.py (new) passes and fails before the change: hygiene_scan_project's root-file rule (called with a fake canvas reply that reports one added file at the project root) returns no root_file finding when that file name is in the task's own new_files: or files: (read from the task file of the room's goal record), and still returns one for an added root file the task does not name; a file in new_files: that is a secret or a junk pattern is still reported as such."
generated_by: agent
proposed_on: 2026-11-19
files: devtools-stacks/rig-core/rigcore/gate/hygiene.py, devtools-stacks/rig-core/rigcore/git.py
new_files: tests/test_hygiene_task_files_are_not_root_files.py
estimate_h: 3
assumptions:
  - "The goal record gives the room's task id and project, from which the task file under docs/TASKS can be read through the helpers the gate already uses (taskfile.read_task) -> if the file cannot be read, behave as today (a finding), never as if every file were named."
---

# A file the task itself creates is not an unknown root file

## What it is / what it should become

The merge hygiene gate flags every file added at the project root that is not a known config. The only task-aware exception is the name PROJECT-MAP.md, matched against the room's title. vbb-10 stage s2 exists to create `eslint-suppressions.json` at the root of vue-block-builder and names it in `new_files:`; the gate refused the merge for it, so a finished stage waited for a person. A root file the task's own `files:` or `new_files:` names is the task's point, not litter. The task file is the authority, not a hard-coded list.

## How to check it is done

`python3 -m pytest tests/test_hygiene_task_files_are_not_root_files.py tests/test_hygiene.py` passes; the new file fails on the base.

## Boundaries

Only the root_file rule changes. The junk, binary, mass-delete, big-file and secret findings stay as they are, also for a file the task names. No change to `HYGIENE_ROOT_CONFIG_ALLOW` itself and no edit of the vue-block-builder project. Nothing is restarted.
