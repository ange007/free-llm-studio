---
id: rig-autodispatch-2026-09-27-a-project-can-run-rooms-in-parallel
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-09-27: 'can we change the one-room-per-project limit - check only whether the same files
    change, or something else - because we lose the ability to make parallel changes.'"
  - "components/pie-js has 12 open tasks. Under the one-room-per-project lock (BUSY_STATES in
    rig-autodispatch, and the dispatch guard in review-server) they run strictly one after another, even
    though each room already has its own worktree and branch."
  - "What the lock protects today, measured:
    (1) the shared node_modules - room trees symlink `components/<p>/node_modules`, and pie-js-12's room ran
    `npm install` in a shared tree on 2026-09-26, around its SIGBUS failures;
    (2) the shared test database of the PHP apps (kontrl, vicus);
    (3) branches touching the same files, which the merge-tree check and the conflict resolver handle;
    (4) one preview/demo port per project."
acceptance: "a per-project setting 'паралельних кімнат' (1-3, default 1) on the /tasks page, stored with
  the other project policy; rig-autodispatch and the panel's dispatch guard allow a second room in a
  project only when that project's setting allows it AND the project is marked parallel-safe AND the
  candidate task's evidence paths do not intersect the files the running rooms' branches already change
  (`git diff --name-only <base>..<branch>`); rooms in a parallel project cannot run `npm install/ci/add`
  (or yarn/pnpm equivalents) into the shared node_modules - a canvas pre-tool hook refuses with the reason
  and dependencies are installed by the rig (sk-run install); kontrl and vicus stay at 1 until each tree has
  its own test database; proven by two pie-js rooms running at once on disjoint tasks, both reaching their
  ending with a green gate, and a third, overlapping task being held with the overlap named."
generated_by: owner
proposed_on: 2026-09-27
---

# A project can run rooms in parallel

The fleet cap (MAX_ACTIVE = 2 running rooms) and provider quotas still bound total throughput. Parallelism
inside a project matters when one project holds most of the queue, which is pie-js today.

## Rules
- **Per-project limit:** 1-3, set on /tasks next to the automation selector.
- **Parallel-safe flag:** a project is safe only when nothing a room touches is shared across trees
  except read-only dependencies. Components with node_modules qualify once the npm hook exists. PHP apps
  with a shared test DB do not yet.
- **Overlap check:** the candidate task's `evidence` file paths (and its title's named files) against each
  running room's changed files. An empty intersection is required. An unknown result (no evidence paths)
  counts as overlap and the task is held; say so.
- **Merge order:** unchanged. Whichever passes review first merges; the other gets a merge-tree check and,
  if it conflicts, the existing conflict resolver.
- **Preview:** one demo stack per project. A second room's preview queues behind the first, or uses a
  per-room port if sk-run supports it.

## Outcome (2026-09-27, agent build)

Implemented and installed on 109, parity-verified. What is proven, and how:

- **The setting.** `parallel_rooms` (1-3, default 1) and `parallel_safe` (default false) live beside the
  existing automation level in `/var/lib/review-server/project-policy.json`, mirrored to the bridge
  (`/opt/stacks/oh-telegram/data/project-policy.json`) and now also to the canvas's own hook directory
  (`/root/.openhands-canvas/hooks/project-policy.json`, `deny-npm-install.py`'s own copy) -
  `mirror_project_policy_to_bridge()` writes both. The file keeps the old plain-string shape
  (`{"project": "auto-merge"}`) whenever both new fields are at their default, and only grows the dict
  shape (`{"level", "parallel_rooms", "parallel_safe"}`) once a person raises one - `project_policy_entry()`
  reads either. Edited on /tasks next to the automation selector (a second `<select>` 1/2/3 and a
  checkbox beside it, per project group header).
- **The count + overlap rule**, in both places named in the acceptance:
  - `review-server`'s `dispatch_project_guard()` (replacing the old single-room check and the old
    one-room-per-project loop in `dispatch_task()`);
  - `rig-autodispatch`'s `project_usable()` (the count/limit/safe check) and `judge_task()` (the
    per-candidate overlap check, given the project's own holding rooms).
  Both call the same shape of logic: `task_evidence_paths()` (backtick-quoted paths in the task's
  `evidence:` field and title), `branch_changed_files()` (`git diff --name-only <base>..<branch>` in the
  project's own checkout), `_path_overlaps()` (either direction, file-or-directory). A task naming no
  evidence path counts as overlap and is held with the reason logged; every hold names the overlapping
  files or the rooms already there.
- **The npm hook**: `devtools-stacks/canvas-workspace/deny-npm-install.py`, registered in
  `hooks-dispatch.py`'s `ORDER` right after `deny-db-reset`. Reads the project id off a room's own
  worktree leaf (mirroring `deny-shared-checkout-writes.py`'s own resolution) and its own mirrored
  `project-policy.json`; refuses `npm install/ci/i`, `yarn add/install`, `pnpm add/install` only when
  that project is marked parallel-safe. A non-parallel-safe project's rooms are untouched - verified live
  on 109 with disposable scratch fixtures (see below), no real project or room touched.
- **kontrl/vicus stay at 1**: nothing in this change raises anyone's setting; the shared-test-DB question
  is unresolved and untouched, so both stay at the default (1, not parallel-safe) until a separate task
  gives each its own database.

**Proof performed (synthetic, tiers 1-3, `rig/run-tests`):** 32 new regression tests
(`tests/test_project_parallel_dispatch.py`, `tests/test_deny_npm_install_hook.py`), against a real
scratch git repository (never a git stub) and fixture rooms:
- limit 2, safe: a disjoint task dispatches (`dispatch_project_guard()`/`judge_task()` return
  "usable"), an overlapping one is held with the overlapping file named, a task with no evidence path is
  held and says so;
- limit 1 (the default, and every project's setting today): unchanged - a second room refuses outright,
  same as before this change;
- not safe: unchanged even at limit 2 - still refuses;
- the npm hook: refuses every named install verb in a parallel-safe project, passes every ordinary
  command through, and is a no-op for a project not marked parallel-safe, for a room with no worktree of
  its own, and for a non-shell tool.
Full suite: `rig/run-tests` tiers 1-3 green except 7 pre-existing failures (2 in
`test_ceiling_handover_keeps_one_branch.py`, 5 in `test_hygiene.py`) confirmed present on `origin/main`
before this change too (reproduced against a clean `origin/main` worktree) - neither file touches
`review-server` or `rig-autodispatch`, so these are unrelated. `rig/run-tests --tier 4` (live, read-only
panel-smoke) ran clean after install: 0 findings.

**Live install, parity and dry-run (109, read-only beyond the four files themselves):**
- md5 parity confirmed for all four files (`review-server`, `rig-autodispatch`, `hooks-dispatch.py`,
  `deny-npm-install.py`) between the repo and the live host after install.
- `rig-autodispatch --dry-run` before and after install produced the **same decisions** for every one of
  the 28 open tasks across 6 projects (0 eligible, 19 held, 5 audit-excluded, 4 other, both times) -
  `components/pie-js` (12 tasks, room `d7f3fbf3` running, policy still the plain string `"auto-merge"` ->
  limit 1, not safe) and `vicus` (5 tasks, room `dd27b3bd` running) are held exactly as before, only the
  refusal wording is more informative now ("room(s) ... working there (limit N)" instead of "room ... is
  working there") - nothing depends on the old exact string (checked: no other file in the repo greeps
  for it).

**What is NOT proven, and is left to the operator by design (see the task brief):** the acceptance's own
"two pie-js rooms running at once on disjoint tasks, both reaching their ending with a green gate" - that
needs `components/pie-js` actually raised to `parallel_rooms: 2` + `parallel_safe: true`, which nobody but
the operator was to do, after reviewing this change.
