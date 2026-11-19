---
id: rig-dispatch-2026-11-09-the-readiness-e2e-check-runs-in-a-tree-and-a-refusal-is-retried
project: free-llm-studio
status: done
severity: major
source: measurement
estimate_h: 3
files: devtools-stacks/rig-core/rigcore/onbase.py, tests/test_the_readiness_e2e_check_runs_in_a_tree_2026_11_09.py
check: rig/slot-test <slot> tests/test_the_readiness_e2e_check_runs_in_a_tree_2026_11_09.py
evidence:
  - "2026-11-09: pie-js-70, pie-js-72 and pie-js-73 parked check_unmeasurable: the dispatcher's run of their Playwright check on the base was refused by sk-run with: e2e <component> runs in a room's own tree: pass --in=<tree id>."
  - "devtools-stacks/app-host-scripts/sk-run-e2e.sh:127-128: component_e2e denies the run when no worktree is given (WT_DIR empty): it builds and writes bundles into the tree it runs in."
  - "devtools-stacks/rig-core/rigcore/onbase.py:52-62 run_steps adds worktree to the sk-run call only when its caller gives one; devtools-stacks/rig-core/rigcore/onbase.py:70-82 red_on_base (the readiness run of a check on the base) calls run_steps(steps, app_of(project)) with none, so every e2e step of a component check is refused there."
  - "devtools-stacks/rig-core/rigcore/onbase.py:406: a refused run is recorded as unmeasured, and devtools-stacks/rig-core/rigcore/dispatcher/eligibility.py:439-444 (proved_nothing) turns that into a check_unmeasurable owner park for a file the owner wrote."
  - "devtools-stacks/rig-core/rigcore/gate/base.py:70-113 (fail_to_pass) already runs a plan in a scratch tree it makes and removes (_onbase.run_steps(only_tests, app, key)): the pattern to follow."
acceptance: "tests/test_the_readiness_e2e_check_runs_in_a_tree_2026_11_09.py (new) fails before the change and passes after it: red_on_base for a component whose check is a Playwright spec calls the sk-run tool with a worktree key (a scratch tree made and removed around the run), and a refusal whose text contains `pass --in=` or `room retired` is answered unreachable (asked again later), never unmeasured and never a check_unmeasurable park; a real red run and a green run keep their answers; tests/test_check_measurable_before_dispatch.py stays green."
---

# The readiness e2e check runs in a tree, and a refusal is "could not measure"

The dispatcher runs a task's check on the base before the first room, but for a component's Playwright check it passes no tree, sk-run refuses, and
the refusal is read as "the check proves nothing" and parked on the owner (evidence 1-4).

## What changes

1. `tests/test_the_readiness_e2e_check_runs_in_a_tree_2026_11_09.py` (new): the cases in the acceptance, with a fake sk call.
2. `devtools-stacks/rig-core/rigcore/onbase.py`, `red_on_base`: when a step of the plan is an e2e one (`_plan.is_e2e_step`) of a component, make the scratch tree at the base
   head the way `gate/base.py` `fail_to_pass` does (tree, install_deps, `run_steps(..., key)`, always remove it); other checks run as now.
3. Same file, where a run's answer is read: a refusal that only says the run had no tree (`pass --in=`, `room retired`) is `UNREACHABLE`, so the existing
   retry (`once` and `RETRY_S`, line 386) asks again and `proved_nothing` is not reached.

## How to verify

`rig/slot-test <slot> tests/test_the_readiness_e2e_check_runs_in_a_tree_2026_11_09.py`, then `rig/slot-test <slot> tests/test_check_measurable_before_dispatch.py`.

## Out of scope

sk-run's rule itself (the canonical checkout must never get an e2e run), the merge gate's e2e run (`devtools-stacks/rig-core/rigcore/gate/e2e.py`), suites and unit checks.

## Outcome (2026-11-11)

Done in ebda1bc9 + 693ae1f2 (installed), together with rig-dispatch-2026-11-11-a-gave-up-card-means-a-real-owner-decision.
`onbase.red_on_base` runs a component e2e check in a scratch tree (`run_in_scratch_tree`, as the measure job `RED_JOB`); "pass --in=" / "room retired"
is `unreachable`; a kept refusal is measured again; the three `check_unmeasurable` parks closed (`parked.park_over` `rig_refusal`).
Tests: tests/test_a_park_ends_with_its_cause_2026_11_11.py (the onbase cases), tests/test_check_measurable_before_dispatch.py green in slot gaveup1111.
Live: the first job timed out on `git worktree add` over NFS under load (60 s) and left a locked registration - 693ae1f2 gives the tree git calls 600 s and removes
with `--force --force`. Job e89b5887 (pie-js-70, base 7af8d1c7): tree onbase-pie-js-7af8d1c777 made, deps installed, the spec ran on 105 and answered
GREEN on the base ("на базі перевірка зелена"), tree and registration removed (0 left).
