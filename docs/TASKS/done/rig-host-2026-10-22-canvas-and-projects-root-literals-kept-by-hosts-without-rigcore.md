---
id: rig-host-2026-10-22-canvas-and-projects-root-literals-kept-by-hosts-without-rigcore
project: free-llm
source: audit
severity: low
priority: P3
estimate_h: 4
depends_on: []
evidence:
  - "Audit F11 (`docs/research/2026-10-22-decisions-without-one-owner-audit.md`), steps 1-4 done in rigcore and on the devtools host (`rigcore.common.config`: `goal_dir`, `projects_root`, `kit_stacks`, `litellm_mirror`, `canvas_project_path`, `canvas_to_host`). What is left is on hosts that cannot import rigcore, or that is generated or read by people."
  - "Repeated default `rigconf.get(\"PROJECTS_ROOT\", \"/mnt/mega\")`: host-scripts/{rig-overseer:110, project-map:440, project-shapes:29, oh-hooks-apply:28, shared-map-gen:37, project-notes-publish:25, canvas-workspace-guard:28, canvas-worker-profiles:43, rig-stack-env:209, oh-skills-lint:17, site-watch:67, rig-worktree-gc:82, shared-checkout-write-watch:54}, litellm/oh-model-bench:31 (13 scripts, one default each; `rigconf` has no `projects_root()` and so no one place for the default)."
  - "Canvas root `/workspace` as a literal where rigcore is not imported: host-scripts/shared-checkout-write-watch:67 (`CANVAS_ROOT`, with its own `local()` translation), host-scripts/shared-map-gen:40 (`SANDBOX_ROOT`, written into the map the agent reads), host-scripts/room-failures:102 (a table of shell patterns, `rm -rf /workspace/...`), host-scripts/rig-stack-env:253 (the generated env of oh-telegram: this IS the generator), host-scripts/oh-workspace-scan.py:16 (runs inside the canvas container), oh-provision (shell, the mount target)."
  - "App-host root `/opt/data/cloud/mega/Domains` as a literal: app-host-scripts/{sk-validate.py:41, sk-demo.py:51, project-dir-perms-guard:34, shared-perms-guard:33 (and host-scripts/shared-perms-guard:33), proj-test:55 (env PROJECTS_ROOT), sk-worktree:20-21 (SK_ROOT, SK_CANON: the names sk-run reads now), sk-worktree-rooms:49,169 (SK_TREES), rig-tree-skeletons:33, mega-revert-watch:101}. app-vendor-guard and projects-root-watch already read `APP_HOST_PROJECTS_ROOT`."
  - "Seven canvas hooks repeat `SHARED_ROOTS=/workspace:/projects:/opt/data/cloud/mega/Domains` as the default of an env read (canvas-workspace/{hooks-dispatch,record-dirt,deny-npm-install,deny-test-runner,deny-canonical-tree-writes,deny-shared-checkout-writes,deny-project-root-ops}.py). No generated env reaches them today (`oh-hooks-apply` writes the hooks line, not env)."
  - "The same four path views as three literal lists held equal by `tests/test_rigcore_git_safe_prune.py`: rigcore `git.VIEW_ROOTS_DEFAULT` (derived from config now), `rig-worktree-gc` VIEW_ROOTS default (:104), `sk-worktree` PRUNE_VIEW_ROOTS."
  - "`rigcore/records.py` `WORKTREE_ROOT_WAS = \"/opt/data/cloud/mega/Domains/.worktrees\"` is the old worktree root as records spell it; it equals `config.CANON_ROOT + \"/.worktrees\"` by default and was left a literal because tests point CANON_ROOT at a temporary directory (allow-listed in `tests/test_one_place_per_path_2026_10_22.py`)."
acceptance: "(1) `rigconf.projects_root()` holds the one default and the 13 scripts above call it (a test holds `rigconf.PROJECTS_ROOT_DEFAULT` equal to `rigcore.common.config.PROJECTS_ROOT_DEFAULT`). (2) The canvas hooks get `SHARED_ROOTS` from a generated env (`oh-hooks-apply` or the canvas stack's env) and carry no default but a safe empty one, or one filed reason why not. (3) The app-host scripts read `SK_CANON` (or `APP_HOST_PROJECTS_ROOT`) through one sourced part, the way `sk-run-base.sh` carries the base rule, and the literal stays in that part only. (4) `rig-worktree-gc` and `sk-worktree` take the view roots from one place the test no longer has to hold equal."
generated_by: the agent that did audit F11 steps 1-4
proposed_on: 2026-10-22
---

# Canvas and projects-root literals that hosts without rigcore keep

Audit F11 made `rigcore.common.config` the one reader of where things are on the devtools host and in the bridge: the goal-records directory (`RIG_GOAL_DIR`, six old names
read as aliases), the projects root, the repository's mirror (`KIT_DIR`, `LITELLM_MIRROR`) and the canvas's view of the tree (`CANVAS_PROJECT_ROOT`, `WORKTREE_ROOT`).
`tests/test_one_place_per_path_2026_10_22.py` keeps a literal out of rigcore. The hosts without rigcore (104, 105, serv1) and the canvas side still spell the same places
by themselves; the lists in the evidence are every one found on 2026-10-22.

## What changes
- A projects-root reader beside `rigconf.get` (a default in one place), then the 13 scripts call it.
- The canvas hooks' `SHARED_ROOTS` arrives as generated env (or the hook reads the one file the generator writes).
- The app-host scripts read their root from one sourced part.

## Out of scope
The base-branch rule (F6) and the key shapes (F5): done in their own changes.

## Done (2026-10-25, design docs/design/2026-10-25-project-sources-and-sync.md s2)
- (1) `rigconf` holds the one default and the alias list (`PROJECTS_ROOT_DEFAULT`, `APP_HOST_PROJECTS_ROOT_DEFAULT`, `CANVAS_ROOT_DEFAULT`,
  `ROOT_ALIASES`, `PROJECTS_MOUNT_DEFAULT`) and the readers `projects_root`, `app_host_projects_root`, `canvas_root`, `view_roots`,
  `projects_mount`, `kit_path` (CLI: `rigconf.py root|app-root|canvas-root|view-roots|mount|kit`); every script of the evidence calls them;
  `tests/test_projects_root_one_place.py` holds rigconf, `rigcore.common.config` and `canvasroots` equal and greps every live file.
- (2) the canvas hooks read `SHARED_ROOTS` through one module beside them (`canvas-workspace/canvasroots.py`); rig-stack-env writes it into
  agent-canvas/.env and the compose file passes it. Its fallback is the alias list, not empty: an empty list makes every guard fail open.
- (3) the app-host scripts read the root through rigconf (python: `rigconf.app_host_projects_root()`; shell: `rigconf.py app-root`), the one
  reader on every host, instead of a sourced shell part: one reader for both languages.
- (4) rig-worktree-gc, sk-worktree and rigcore.git take the view roots from `view_roots()`; no list is held equal by hand any more.
