---
id: rig-core-2026-11-26-the-rig-measures-checks-of-its-own-repo
project: free-llm-studio
source: measurement
severity: major
depends_on: []
evidence:
- "Room 02f6a1c0 (task rig-core-2026-11-21-module-level-import-cycles-of-rigcore-only-fall, project free-llm-studio) finished with review ok after 5 rounds, and the merge refused: no measured run on that head, because the check step answered `unknown app 'free-llm-studio'`. No task of this project can be merged by a room today."
- "devtools-stacks/app-host-scripts/sk-run:373-375 refuses an unknown app; `is_project_app` (devtools-stacks/app-host-scripts/sk-run:56) accepts applications with a stack, component and library trees, and standalone projects (a top-level directory whose files resolve to a toolchain pack)."
- "The python packs (devtools-stacks/app-host-scripts/toolchains/python313/pack.toml and its siblings) resolve a project by the python project files their [detect] section names at its root. The repository root has none of them, so it resolves to no pack and is not a standalone project."
- "docs/TASKS/proposed holds 211 task files; tests/proposed-tasks-not-ready.json lists 31 whose check is unmeasurable, most of them tasks of this project."
acceptance: "A new test tests/test_repo_is_a_python_project_2026_11_26.py shows that the repository root resolves to a python pack through the generic pack detection (packspec.resolve_project on the repository tree) and that the unit suite of that pack would run a named test file of this repository; it fails before the change and passes after, and tests/test_toolchain_packs_python_pio_godot_2026_11_25.py stays green."
files: "pyproject.toml, requirements-test.txt, tests/test_repo_is_a_python_project_2026_11_26.py"
new_files: pyproject.toml, requirements-test.txt, tests/test_repo_is_a_python_project_2026_11_26.py
check: "python3 -m pytest tests/test_repo_is_a_python_project_2026_11_26.py"
generated_by: agent
proposed_on: 2026-11-26
priority: P1
estimate_h: 6
---

# The rig's own repository is an ordinary python project for the packs

Rooms can work on any project but this repository: its checks are sent to sk-run on the app host, which knows the repository as no kind of
project, so nothing is measured and no task of it can merge. The fix must be generic, not a special case for the rig: the repository becomes an
ordinary python project that the existing python packs resolve, exactly as any user's python project would.

Stages (each mergeable on its own, each with its test):

1. A root `pyproject.toml` with the pytest settings the suite already uses (test paths, markers) and a `requirements-test.txt` with what
   the tests import, so the python pack resolves the repository root (the version from `requires-python`).
2. Mark the tests that need the rig's own hosts or tools the pack container lacks (a newer git, the CT 109 slots, live hosts) with one
   pytest marker, and make the pack's unit run skip that marker, so a room's named test file runs where it can and says why where it cannot.
3. Prove on a sample: three existing test files of this repository run green in the python pack container.

Out of scope: a project kind or any code path that exists only for the rig's own repository; running the whole suite or the browser tests
from a room (the operator keeps them).
