---
id: rig-merge-2026-11-19-an-owner-edit-of-a-task-files-front-matter-does-not-block-the-merge
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "Implemented by the deploy commit 565489a1 (2026-11-19), whose message did not name the task: a front-matter-only edit of the room task file is committed on the base before the merge; tests/test_task_file_front_matter_edit_does_not_block_the_merge.py, tests/test_task_file_front_matter_commit_is_safe.py. Closed by the 2026-11-21 triage."
source: review
severity: major
evidence:
  - "Task kontrl-e2e-61 stage s3: its merge was refused with 'the merge touches files with an uncommitted change (author not established ...)'. The kontrl main tree shows, by git diff on the stage's task file, exactly one uncommitted added line in the front matter: cleared_on: 2026-11-14 (file modified 2026-11-15 02:35 UTC). Not verified: that the refused merge touches this very file (the room's branch is expected to move it into done/); the same tree also holds a second modified file, a done/ task of kontrl-e2e-51 with a real edit of its measurement text, which the guard may equally have meant."
  - "devtools-stacks/rig-core/rigcore/merge/dirt.py:187-191 - with no ledger entry and no room's branch or tree holding the same bytes, a dirty path is attributed KIND_UNKNOWN ('author not established'); devtools-stacks/rig-core/rigcore/merge/dirt.py:219-220 words it as the refusal, and devtools-stacks/rig-core/rigcore/merge/dirt.py:224-231 (resolvable) never lets the rig clear an unknown writer's change."
  - "devtools-stacks/rig-core/rigcore/audit/judge.py:95 - the owner notice says 'Edit the task file (or write cleared_on: with today's date) and the rig tries again': it invites a hand edit that nothing commits. The panel's own clear (devtools-stacks/rig-core/rigcore/panel/taskfile.py:95-97) writes a full timestamp and commits it (split.commit_files); the hand-written value here is a bare date and no 'task cleared' line for the stage is in the actions log (grep -a 'task cleared' for the stage id)."
  - "Hypothesis, not verified: that the owner wrote the line by hand. No code path found that writes cleared_on without committing; the ledger folder for this project could not be read."
acceptance: "tests/test_dirt_cleared_on_only_edit_2026_11_19.py (new) passes and fails before the change: with a scratch project whose main tree has a task file whose only uncommitted difference from HEAD is a cleared_on: line in the front matter, and a room branch that moves that file into done/, attribute_dirt/resolvable treat the change as the owner's lever, the merge path commits it first (or reads the committed file) and the merge is not refused; a task file with any other uncommitted difference (body or another front-matter key) still gives the unknown-author refusal; and the notice built at audit/judge.py:95 names the panel's clear action rather than a hand edit."
generated_by: agent
proposed_on: 2026-11-19
files: devtools-stacks/rig-core/rigcore/merge/dirt.py, devtools-stacks/rig-core/rigcore/audit/judge.py
new_files: tests/test_dirt_cleared_on_only_edit_2026_11_19.py
estimate_h: 4
assumptions:
  - "Committing the owner's lever is allowed for the rig because it commits the same line itself through the panel's clear (devtools-stacks/rig-core/rigcore/panel/taskfile.py:95-97) -> if committing in the main tree is not allowed at merge time, the alternative is to compare the dirty file with HEAD, ignore a difference that is only cleared_on:, and merge over it with the owner's line kept; pick one and say which."
---

# An owner edit of a task file's front matter does not block the merge

## What it is / what it should become

kontrl-e2e-61 stage s3 was refused at the merge because files the merge touches carry an uncommitted change nobody can attribute. One such change is a one-line edit in the stage's own task file: `cleared_on: 2026-11-14`. The dirt guard cannot name who wrote it, so it refuses and waits for a person, although the line is the owner's own documented lever and the file is a task file, not source.

The guard should recognise the case where the only uncommitted difference of a task file is the `cleared_on:` key and treat it as the owner's lever (commit it the way the panel's clear does, or keep it when the merge moves the file). Any other uncommitted change in a file the merge touches still stops the merge as before. The audit notice should point the owner to the panel's clear, which commits, so the situation stops being created.

## How to check it is done

`python3 -m pytest tests/test_dirt_cleared_on_only_edit_2026_11_19.py tests/test_dirty_tree_attribution.py` passes; the new file fails on the base. The fixtures use a scratch git repository like `tests/test_dirty_tree_attribution.py`.

## Boundaries

Do not touch the kontrl tree or its task file: the live line stays as it is. No relaxing of the guard for source files, for a person's other edits or for an unknown author in general. Nothing is restarted.
