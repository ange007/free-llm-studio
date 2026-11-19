---
id: rig-apphost-2026-11-09-a-worktree-slot-writes-its-meta-file-into-the-rooms-tree
project: free-llm
source: measurement
severity: moderate
evidence:
  - "devtools-stacks/app-host-scripts/slotenv.py:250 puts .slotenv-meta.json in slot_dir(project, key); for a slot made by create_from_worktree (proj-test --in <tree>) the slot is a link to the tree itself, so the file lands in the room's worktree"
  - "2026-11-09 room 0859ba47 (pie-js-55): after an operator ran `proj-test components/pie-js unit --in <the room's tree>`, the gate's round check reported 'files outside the task (1): .slotenv-meta.json' and rolled the room back a round"
acceptance: "tests/test_slotenv_worktree_meta_outside_tree.py::test_a_worktree_slot_keeps_its_meta_outside_the_tree fails before the change and passes after it: a slot made by create_from_worktree on a temporary git tree leaves `git status --porcelain` of that tree empty, and slot status/reset still read the slot's meta; the rest of the slotenv tests stay green."
generated_by: agent
proposed_on: 2026-11-09
estimate_h: 2
files: devtools-stacks/app-host-scripts/slotenv.py, tests/test_slotenv_worktree_meta_outside_tree.py
check: python3 -m pytest tests/test_slotenv_worktree_meta_outside_tree.py
---

# A worktree-link slot writes its meta file outside the room's tree

## Why

A slot made from a room's worktree is a link to that tree, so the slot's own record is written into the room's files (evidence 1); the merge gate then counts it as the room's work outside the task (evidence 2).

## What changes

1. `tests/test_slotenv_worktree_meta_outside_tree.py` (new): make a temp git repo, call `slotenv.create_from_worktree` on it with a temp slot root, assert `git status --porcelain` is empty and the meta is readable through the functions that read it (slotenv.py lines 996, 1057, 1182).
2. `devtools-stacks/app-host-scripts/slotenv.py`: the meta path of every slot is under the slots root, keyed by the slot name (e.g. `<root>/.meta/<slot>.json`), never inside the slot's tree; the readers at 996/1057/1182 read it from there, with a fallback to the old in-tree path for slots made before the change.

## How to verify

`rig/slot-test <slot> tests/test_slotenv_worktree_meta_outside_tree.py` red before, green after; the other slotenv tests stay green.

## Out of scope

proj-test's command line, slot naming, sk-run.
