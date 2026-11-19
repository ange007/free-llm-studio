---
name: rig-change
description: How to change the live free-llm rig safely - idempotent patch scripts, deploying to the right host, restarts, md5 parity between repo and host, committing, filing task files, and delegating to subagents. Use for any edit to bridge.py, review-server, rig-autodispatch, gateway files, host scripts, or when writing a docs/TASKS file.
---

# Changing the rig

## Patch discipline (every live change)
1. **Check parity first.** The live md5 must equal the repo copy on `installed` (what is deployed): `git show origin/installed:<path> | md5sum` on one side, `md5sum` on the host on the other. If they differ, stop. Someone else, or an unfinished install, owns the difference.
1.5. **Run `rig/run-tests` before installing** any change to `bridge.py`, `review-server`, `panel.js`,
   `rig-autodispatch` or the gateway tools - from WSL, at the repo root. Add a regression test
   (`tests/`) for any bug you fix, named after it, and show it fails against the pre-fix code before
   it passes against yours. A panel change (`review-server`, `panel.js`) also gets
   `rig/slot-test <slot> --panel-smoke` after install (it runs on CT 109 against the live panel; never run
   `rig/panel-smoke` itself on the operator machine) - it is read-only (opens pages, toggles groups and
   filter chips, never presses an action button; any write request is aborted and reported) and is the
   post-deploy check for that surface. Pages' own browser tests: `rig/slot-test <slot> --tier3 [files]`.
2. **Write an idempotent script** `rig/.<slug>.py`. Copy the style of
   `rig/.a-failed-preview-offers-no-retry-on-the-same-code.py`:
   - a docstring naming the measurement that motivated it;
   - exact anchor strings, exiting non-zero on a miss;
   - a marker string, so a second run prints "already installed";
   - `ast.parse` (Python) or `bash -n` (shell) before writing;
   - a `.bak-<slug>` backup;
   - post-install assertions.
   - **Carry anchors plus replacement hunks (or a unified diff), never a whole-file copy.** A script
     that embeds the entire pre-patch target (base64/gzip'd or not, keyed off one whole-file md5) is
     unreviewable by anchor and bloats `rig/` for no reason once it has shipped - measured at 4 such
     scripts over 200 KB, 1.4 MB together (`rig-repo-2026-09-29-patch-scripts-carry-whole-copies-of-
     the-files-they-patch`). `tests/test_patch_scripts_stay_small.py` fails any *new* `rig/.*.py` over
     100 KB - there is no allow-list; if a change genuinely cannot be expressed as anchored hunks, say
     so in the task file instead of writing a bigger script.
   - **Once installed and confirmed on `origin/installed`, move the script** to `rig/applied/<yyyy-mm>/`
     (the month it was added, `git log --format=%ad -1 --date=format:%Y-%m -- <path>`) - unless a
     test, another script, a skill or a doc still opens it by its `rig/` path, in which case it stays
     put and the reference is what should change first. The content ships either way; `rig/applied/`
     is where a shipped patch's own script goes to stop being read as live.
3. **Install it the way the file demands.**
   - `/opt/stacks/studio-bridge/bridge.py` is a **single-file bind mount**: write it in place (`cat new >
     bridge.py`), never `os.replace`, then `docker restart studio-bridge` and check
     `docker logs --since 2m studio-bridge`.
   - Everything else: a temp file in the same directory, keep the mode, then `os.replace`, then restart
     its unit (`review-server`, ...).
   - Gateway `config.yaml` is generated. Change `model-plan`, then run `model-plan --verify`, then
     `model-plan --apply --write`, which reloads litellm. Afterwards check liveliness, the query-engine
     RSS and the callbacks list.
4. **Copy the live file back** into the repo and show the md5 is equal. Skipping this left three gateway
   files behind the live ones for a day.
5. **Prove it on a real case,** not only a dry run. Say plainly which branches were not exercised live.

## The `rigcore` package (rig-core split, from step 00 on)
`devtools-stacks/rig-core/rigcore/` is what `bridge.py`, `goal-watch.py` and the host's
`review-server` all import (design `docs/research/2026-09-29-rig-core-module-design.md`). It changes
the discipline above in three ways:
- **The unit of parity is the module, not the one 23k-line file.** `rig/mcp/hosts.toml`'s
  `[[deploy_parity_tree]]` names `devtools-stacks/rig-core/rigcore` -> 109
  `/usr/local/lib/free-llm/rigcore`; `rig-ops deploy_parity` compares every `*.py` file plus the
  installed release's own `MANIFEST.json` sha. `goal-watch.py` is in the plain `[[deploy_parity]]`
  list too - it was missing before step 00 and nothing caught that its live copy could drift.
- **No patch scripts for `rigcore`.** A change lands in git first, then
  `devtools-stacks/rig-core/install --ref <sha on origin/main>` deploys that exact commit by staging a
  release under `.rigcore-releases/<sha12>/` and atomically re-pointing the `rigcore` symlink at it
  (never hand-edit a module on 109). `install` again on the same ref prints "already installed" and
  exits 0; `install --rollback` re-points the symlink at the previous release and restores
  `bridge.py` from its `.bak-<sha12>`. Patch scripts are still how everything *outside* the package
  (bridge.py's own thin entry-point lines, `review-server`, host scripts, gateway files) gets
  installed - the whole-copy rule for those is unchanged.
- **The per-module precheck.** `install` refuses to proceed when a module the new ref changes has a
  live md5 that does not match the currently-installed release's md5 for that module - the same "live
  md5 must equal what came before" rule as `deploy_parity`, just checked automatically, per module,
  at install time rather than by hand before a patch script runs.

**Rules for parallel work after the split** (design section 7 - a move step or a `rigcore` change
follows these; step 00 installs them here for every later step to read):

*Module ownership.*
- Every change names the `rigcore` modules it edits, in its task file's frontmatter as
  `touches: [rigcore/merge/finish.py, …]` and in the brief given to a subagent.
- One agent per module at a time. Two agents may work the same day if their `touches:` lists do not
  intersect.
- The operator checks the intersection before dispatching. `install`'s per-module precheck enforces
  the same rule at deploy time: it refuses a module whose live md5 is not the parent's, because
  someone else's change to it is unfinished.

*A move is a move.*
- A commit that moves code changes no behaviour and renames nothing. It passes
  `rig/rigcore-move-check` (from step 01 on).
- Fixes, renames, comment trims and `except` narrowing are separate commits.
- A comment-trim commit proves it changed no code: the AST with comments and docstrings stripped is
  equal before and after.

*Imports.*
- Import only downward, per `rigcore.LAYERS` (design section 3.2), and only modules, never names
  (`from rigcore import x as _x`, never `from rigcore.x import name`).
- A new upward need means the function belongs lower down, or goes through a hook in `common.hooks`.
  A hook is added only with a line in the design's section 3.2 table.
- `tests/test_rigcore_layers.py` (step 00) enforces both rules with an AST walk of every rigcore
  module, plus the HOST_SAFE-never-references-`_legacy` rule and the size limits below.

*Size.*
- A module over 1,200 lines is a signal to split it. Over 2,000 lines,
  `tests/test_rigcore_layers.py` fails unless the module is on its allow-list with a task id.
- A function over 150 lines gets a split task when it is next changed.

*Comments.*
- A docstring says in five lines or fewer what the function does, and why it is not the obvious
  thing.
- An inline comment states a constraint in three lines or fewer, citing a task id or memory file when
  there is a history.
- Measurements, dates and "what went wrong" narratives go in the task file and the commit body, never
  the code.

*Tests.*
- Stubs are set on the module that owns the name (`rigcore.canvas.oh_get`), not on `bridge` - once a
  name has moved, a stub the old way stops reaching its callers unless the forwarding shim carries it
  (see `_legacy`/the forwarding module class below, deleted at step 19).
- A regression test that proves a fix fails on the pre-fix code uses `conftest.load_rigcore_at(ref)`
  for a `rigcore` module, the package equivalent of `load_bridge_from_source()`.

*Deploy.*
- `rigcore` changes are deployed only by `devtools-stacks/rig-core/install --ref <sha on
  origin/main>`. Never hand-edit a module on 109.

**Until every name has moved (steps 01-18), two mechanisms keep `bridge.py` and every test working
unchanged while a name lives in `rigcore` but is still reached the old way:**
- **`_legacy`:** `rigcore._legacy.bind(globals())`, called once near the top of `bridge.py`, plus a
  module `__getattr__` on `rigcore._legacy` that reads that dict. A `rigcore` module that still needs
  a name not yet moved reads it as `_legacy.<name>`; `moves.json` is what a later step uses to rewrite
  that reference to `_<module>.<name>` once the name actually moves. The ratchet
  (`tests/rigcore-legacy-ratchet.json`) fails if the total `_legacy.` reference count ever grows.
- **The forwarding module class:** when `bridge.py` is registered in `sys.modules` (as in every test,
  never for `goal-watch.py`'s own unregistered load), its class becomes a `ModuleType` subclass whose
  `__setattr__` also forwards the same value onto the `rigcore` module `moves.json` says now owns that
  name - so `module.merge_allowed = stub` in an old-style test still reaches callers inside `rigcore`.

## Commits
- The local rig checkout is behind origin and noisy. Commit through a temp worktree:
  `git worktree add /tmp/wt origin/future`, copy your files, `git add <files by name>`, commit, then
  `git push origin HEAD:future` (every change lands on `future`; never push `installed` or `main` by hand - README.md "Branches"). Never force, never `git add -A`.
- Message: `fix:` / `feat:` / `file:` / `docs:` / `sync:` plus a plain sentence that says what changed
  for the rig. The body carries the measurement. End it with the attribution line the session gives.
- A gateway change is made in `free-llm`, not here. The gateway files (the `model-*`, `provider-*`, `quota-*`, `litellm-*` and
  `llm-*` tools, every proxy callback module, the planner, their units and shared libraries) are the pinned, read-only copy at `core/`
  (`rig/core-bound.txt` lists them; `tests/test_core_pin.py` and the merge gate refuse a hand edit). The flow
  (`docs/OPERATOR.md`, "Changing a gateway file"): fix it in a worktree of `~/Domains/free-llm`, merge into the core's `future`; a core release moves its `main` to
  that tested commit; then on a rig branch from `future` run `rig/core-pin origin/main`, test in a CT 109 slot and `rig/rig-ship`. A rig-only
  coupling does not go into a core file: the core never notifies, never names a host, and takes its settings from `hooks.env`
  (`rig/core-greps` and `tests/test_core_greps.py` hold that line). `tests/test_core_copy_parity.py` fails when a copy of a core file
  appears again under `devtools-stacks/`.

## Owner consent
- **Ask first:** restarting apps on VM 105, stopping guests, deleting rooms, branches or work, anything
  that sends outside the LAN, rotating credentials.
- **Do without asking:** routine patches, restarts of rig services when no room is running, filing tasks.
- **Destructive git** (stash, reset, checkout of files) only after reading `git status`, with a
  `stash push -m "<why, date>"` rather than a discard.

## Task files (`docs/TASKS/proposed/<id>.md`)
File one the same turn you find something worth fixing, before or alongside the fix. The fields, the body and the id are in
`.claude/skills/rig-task-writing/SKILL.md`; submit with `rig-ops task_propose` (the readiness check at the door of the queue), do not write the file by hand.
- The id is `rig-<area>-<YYYY-MM-DD>-<the-problem-as-a-sentence>`; areas are host, bridge, panel,
  canvas, model, core, repo, apphost.
- Frontmatter:
  - `id`, `project: free-llm`, `source` (owner | measurement), `severity` (minor | moderate | important | major);
  - `evidence`: a list of measured facts with numbers, record ids and file:line;
  - `acceptance`: one checkable sentence, proven how;
  - `generated_by`, `proposed_on`.
- The body: why, what changes, and what is out of scope.
- Screenshots go in `docs/TASKS/evidence/<id>/`.
- Move the file to `docs/TASKS/done/` with an Outcome section only when the acceptance is actually met.

## Where tests count
`rig/run-tests` now counts on Windows too (Git Bash + Windows Python/Node), as of 2026-09-28. The 7
failures a Windows run used to show (`tests/test_hygiene.py`, `tests/test_ceiling_handover_keeps_one_
branch.py`) were never console encoding or worktree locking - they were the harness quietly running
against the wrong OS and the wrong path:
- both files stood in for OpenHands' `/bash/execute_bash_command` with a bare
  `subprocess.run(["bash", "-c", ...])`; on a machine with WSL installed this can resolve to
  `C:\Windows\System32\bash.exe` (the WSL launcher) ahead of Git for Windows' own `bash.exe` - confirmed
  by `uname -a` coming back Ubuntu under WSL2, not MSYS, so every Windows temp path the tests built read
  as "No such file or directory" in a Linux root that had never heard of it;
- separately, an account whose `%TEMP%` is set to its 8.3 short-name form
  (`C:\Users\SLUGGA~1.DES\...`) hands Git Bash's own MSYS layer a path it cannot resolve either, even
  once the right `bash` is running.

Fixed in `tests/conftest.py`: `bash_argv(command)` resolves the real Git-for-Windows `bash.exe` next to
`git.exe` (never a bare `"bash"`), and on win32 `tempfile.tempdir` is expanded to its long-path form
once, before any fixture asks for a temp directory. `test_hygiene.py` and
`test_ceiling_handover_keeps_one_branch.py` build their bash argv through `conftest.bash_argv()` now. A
real production bug came out of the same investigation: `hygiene_scan_project` and `base_branch_cmd`
built `git -C @ROOT@ ...` shell text with the path substituted in unquoted - harmless on every Linux
project path (no spaces, no backslashes) but a real shell bug on any OS, fixed by quoting
`@ROOT@`/`@BRANCH@`/`@R@` (installed live on 109, `rig/.an-unquoted-root-breaks-on-a-backslash-path.py`).

So: run `rig/run-tests` on Windows, and trust a green result - every tier (1-3) matched Linux exactly
(936/28/26/27+1-skip on both, 2026-09-28). Still run Linux too when you can (WSL, or a scratch dir on
109 through `pct exec 109`) as the second, independent proof a platform-specific harness fix asks for -
carry the tree over as a `git bundle`, not a plain tarball, so tests that call `git show <ref>` against
real history still work, since 109 cannot reach the app host's `/srv/git/free-llm-studio.git` over the network
(only the WSL key is trusted there). A platform-specific behavior (real Linux-only semantics: symlinks,
POSIX permissions, `/proc`) still gets `pytest.mark.skipif(sys.platform == "win32", reason="...")`,
never a silent pass - and if neither platform is reachable, say so, and let the operator run the suite.

**Use a slot, never a scratch dir you build by hand.** As of 2026-09-30 (design
`docs/research/2026-09-30-test-slots.md`) 109 and 105 both keep a persistent, shared `uv`/`node`/
Playwright-chromium cache behind `devtools-stacks/app-host-scripts/slotenv.py`, so the "no node/uv/
browsers by default, fetch a portable build into /tmp, remove it after" dance above is no longer the
right move on either host - a fresh scratch dir every step was measured at 10-20 minutes each time, and
it never gets any faster. Use `rig-test-env <tier|all> --slot <name>` on 109 for the rig's own suite
(tiers 1-4, `rig/run-tests` underneath - code arrives via `git bundle create - <ref> | rig-test-env ...
--load`, an existing worktree with `--in=<key>`, or `--branch <ref>` from an owner-tree checkout) and
**Running pytest in a loaded slot is `rig-test-env run --slot <name> [--timeout S] [--memory-max 3G] -- <pytest args>`,
never a hand-typed `uv run ... pytest`** (2026-10-07: three hand-started runs plus a hung restic filled 109's 12 GB, hypervisor
load 127). It takes one of `RIG_TEST_MAX_PARALLEL` (default 2) host-wide run slots and waits, naming the holders, when none is
free; caps the run's memory (no swap) and wall-clock; kills the whole process tree on timeout; prints the tail and a one-line
verdict. Exit 4 means the gate stayed shut (nothing ran): wait, do not work around it. No pytest args = the whole tier 1-2 suite.
**Test what the change touches, not the whole project** (owner, 2026-10-07): `git bundle create - HEAD | rig-test-env load
--slot <name>` puts the code in the slot in seconds without running a suite (any `<tier> --load` runs that whole tier first, ~5
min), then `rig-test-env run --slot <name> -- tests/<the files that load what you changed> <the ratchet / md5-pin tests your
files appear in>`. The full suite is for a merge of several branches or a release, once - not after every step.
`proj-test <project> <suite> --slot <name>` on 105 for a project's own suite (`unit`, `typecheck`,
`build`, `e2e-desktop` for a node `components/*`/`libs/*` package; a PHP app delegates straight to
`sk-run`). Name the slot after what you are doing (a task id, a room cid, your agent name), not
`test`/`tmp` - `status` lists slots by name, and two agents picking the same generic name collide on one
slot's lock for no reason. Both front-ends share the lifecycle verbs: `status` (slots, idle time, disk,
running, heavy-job queue, cache sizes), `reset [PROJECT] --slot K` (slot back to its clean head in
seconds, `node_modules` and every cache kept), `reset --full` (wipe that slot), `gc [--days N]` (idle
slots), `reset --all --yes` (every slot and every cache back to default). Call them by full path
(`/usr/local/bin/rig-test-env` on 109, `pct exec 109 -- sh -c` has no `/usr/local/bin` in PATH). Never
run pytest, node or Playwright in the local WSL - a runaway python there took WSL down (~14 GB). Give
your slot a `reset --full` when you are done with it, or let `gc` age it out; never
hand-delete its directory (a `git worktree`-backed slot leaves a stale registration behind a bare
`rm -rf`, and the next attempt to reuse the name fails with "already used by worktree").

## Reaching hosts from a worktree-isolated agent
The sandbox blocks `wsl`, and 109, 104 and 105 trust only the WSL key. Use the Windows OpenSSH client
to the hypervisor, which trusts the Windows key, then go into the guest:
- `ssh root@192.168.1.152 "pct exec 109 -- <cmd>"` (also 104, 110);
- `docker exec <container>` inside 109;
- `qm guest exec 105 -- <cmd>` for the app host.

Pipe scripts through it the same way. If even that fails, say so at the start, build against fixtures,
and hand the operator the exact install commands. Never claim a live proof you did not run.

## Delegating to subagents
- Prefer a precise brief to a lighter model (Sonnet). Keep Opus for verification and judgement.
- Use `isolation: "worktree"` whenever two agents may touch the repo. Never have two agents patch the
  same live file at once: serialise them.
- The brief names the exact files, hosts, anchors, rules (this skill), the proof expected, and what not
  to touch.
- **Verify every claim yourself** before reporting it to the owner: live md5s, the commit on origin, the
  proof output.

## Throwaway files
Throwaway scripts go in `.scratch/`, which git and MEGA ignore; delete them when done. On hosts, use
`/tmp/`, and remove the files.
