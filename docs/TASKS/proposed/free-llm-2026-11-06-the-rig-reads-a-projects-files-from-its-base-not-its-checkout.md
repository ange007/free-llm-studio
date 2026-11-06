---
id: free-llm-2026-11-06-the-rig-reads-a-projects-files-from-its-base-not-its-checkout
project: free-llm-studio
status: proposed
priority: P2
severity: moderate
source: owner-request
estimate_h: 6
files: devtools-stacks/rig-core/rigcore/common/basebranch.py, devtools-stacks/rig-core/rigcore/git.py, tests/test_readers_read_the_base_2026_11_06.py
check: rig/slot-test <slot> tests/test_readers_read_the_base_2026_11_06.py
evidence:
  - "2026-11-06: an agent checked out `spike/fabric-objects-agent` in /opt/data/projects/components/pie-js for ~30 min. No project declared `.freellm/branch`, so `basebranch.working_base` (rule step 2: the checked-out branch) made the spike branch pie-js's base, and readers that open the tree's files read the spike's."
  - "Fixed the same day: `.freellm/branch` declared in pie-js, vue-block-builder, vue-edit-form-inputs; the dispatcher holds a project whose canonical tree is off its declared base (`canon_off_base`, d2f14e9a). Not fixed: readers still open files in the checkout - the dispatcher's docs/TASKS walk (`eligibility`, `taskstate`), validate's base comparison (`ref: ''` = the canonical checkout as it is), project-map, check_on_base, the e2e smoke/known-red read only falls back to the branch when no `decl` is given."
  - "Owner (2026-11-06): files are read from the needed branch through git when the project has git, and from the directory only when it has none."
acceptance: "tests/test_readers_read_the_base_2026_11_06.py: with a fixture project whose canonical checkout is on another branch that changes a task file, `.freellm/e2e-known-red` and a source file, every rig reader of project files (listed in the test by module and function, found by grepping rigcore for reads under PROJECTS_ROOT/CANVAS_PROJECT_ROOT) returns the BASE branch's content (`git show <base>:<path>` or a worktree of the base), and a project with no `.git` is read from the directory; `basebranch.working_base` never returns a branch that is not the declared one when `.freellm/branch` exists, and with no declaration it names the last base it saw for the project instead of a non-room branch the checkout moved to; fails before the change and passes after it."
---

# The rig reads a project's files from its base, not from whatever the checkout holds

A canonical tree checked out on another branch must not change what the rig reads. Read the base through git; read the directory only for a
project without git.
