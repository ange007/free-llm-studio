---
id: rig-host-2026-09-21-the-worktree-gc-refuses-every-tree-and-leaks-1-1-gb
project: free-llm
source: measurement
severity: major
depends_on:
  - rig-host-2026-09-21-the-only-tool-that-can-start-vm-105-runs-on-vm-105
evidence:
  - "15 worktrees, 1.1 GB, under `/opt/data/cloud/mega/Domains/.worktrees` on 192.168.1.247, against
    **one** live conversation (`902c23b8`, the only item from
    `/api/conversations/search?limit=100`). `sk-worktree-gc.timer` runs hourly and is healthy; it logs
    `a tree with no registration and no note, left for a person` for every tree and removes nothing."
  - "**The note is never written for a room's tree.** `scaffold_tree` is the only writer of
    `$ROOT/<key>/.sk-worktree-<app>`, and it runs only from `add` and `prep`. A room's tree goes through
    neither: the agent server creates the worktree inside the canvas container and `bridge.py`'s
    `worktree_rebase_to_local` only rewrites the two `gitdir` files afterwards - `grep -n 'sk-worktree'
    bridge.py` finds teardown `rm -f` calls and not one creation call. Measured: of 15 trees exactly **two**
    had a note, and one of those two (`93547f2e`) held `branch=` **empty**, written by a `prep` that ran
    when the tree's pointer was already the container's `/workspace/...` path so `branch --show-current`
    answered nothing. A note that exists and says nothing is worse than no note - it passes the `-f` test
    and then fails the read."
  - "**The registration is destroyed by this gc itself.** A tree created in the container carries
    `/workspace/<project>/.git/worktrees/<name>` in its admin `gitdir`, a path that exists nowhere on 105,
    so `git worktree prune` deregisters it - and `gc_project` runs exactly that prune at the end of every
    pass, hourly. Measured: `3931ac24`, `3c5e6555` and `bf532be6` still carried `/workspace/...` pointers
    and answered `fatal: not a git repository`; `01638acd` and `2151c8b0` had no `.git` left at all.
    `grep -rln 'worktree prune' /usr/local/bin` names only `sk-worktree` on that host."
  - "**The surviving registration lies about whose tree it is.** `5ff61f5c`, `93547f2e` and `94243826` all
    carry the same in-tree pointer at vicus's single `vicus` admin entry, so `git -C <tree> branch
    --show-current` answers the live room's branch for all three: `93547f2e` reported
    `task/...-5ff61f5c` while its own branch `task/...-93547f2e` exists and is what its 7 uncommitted files
    belong to. Git never permitted a second checkout of one branch - `git worktree list` shows exactly one
    registration - one admin entry is being read by three directories. Same trap `repair_pointers` documents."
  - "**Even a tree with a good note is never collected.** The rule removed a tree only when
    `rev-parse --verify <branch>` FAILED, i.e. the branch had been deleted. Nothing on this rig deletes a
    task branch: vicus still holds `task/...-5ff61f5c`, `task/...-93547f2e`, `task/...-ec726fc7` and four
    `openhands/<uuid>` branches. `ec726fc7` has a correct registration and a correct note and would have sat
    there forever. The rule had no notion of \"the room is gone\"."
  - "**Four trees of no project at all.** `gc_project` only looks at `$ROOT/<key>/<leaf>` for a leaf that is
    a project here, so the four `hookguard-probe` directories were invisible to every pass. Each holds a
    `.git` **directory** with `rev-list --count --all` = 0 and not one file - `git init` leftovers of the
    hook-guard proving runs recorded in
    `docs/TASKS/done/rig-canvas-2026-09-21-a-room-wrote-its-changes-into-the-shared-checkout...md`, whose
    dumped payload names session `7a12e0da` and `/workspace/.worktrees/7a12e0da-.../hookguard-probe`."
  - "**The application host cannot learn which rooms exist.** Measured from 105: `192.168.1.232:8000` and
    `:3000` give no route, and `ssh root@192.168.1.232` answers `Permission denied (publickey,password)`.
    The canvas answers `200` only on the devtools host's own loopback. The trees root is the one thing both
    see - `/mnt/mega` there is `192.168.1.247:/opt/data/cloud/mega/Domains` over NFS."
acceptance: "`sk-worktree gc --dry-run` on 192.168.1.247 names for removal exactly the nine trees listed in
  the manifest below and no other; a following `sk-worktree gc` removes them, leaves the six that hold work,
  and writes them to `$ROOT/.kept-trees`; `sk-worktree-rooms` on the devtools host then delivers that list
  to the owner through the existing notification path. Checked by reading `sk-worktree list` and the
  delivered message, not by assuming the run did what it printed."
generated_by: measurement
proposed_on: 2026-09-21
---

# The worktree gc refuses every tree, and leaks 1.1 GB doing it

## Outcome (2026-09-22, VM 105 back up)

Installed and run. Four patch scripts, each with its own `.bak-*` beside the live file, mode 755
preserved, `bash -n` before every install, each proven a no-op on a second run. Live
`/usr/local/bin/sk-worktree` is `7d277eb1e7256d79b2940d2ed29517de`, and
`devtools-stacks/app-host-scripts/sk-worktree` now matches it exactly.

Two of the four were written because the **first live dry run disagreed with this manifest**, which is
the whole reason for running one:

- `.worktree-gc-a-deletion-loses-nothing.py` - the dry run kept the *empty* `2151c8b0/kontrl` and
  reported it as holding **1695 uncommitted changes**. All 1695 were master's files being absent from a
  directory with no files at all. A deletion loses nothing - the content is in the commit - so only
  M/A/U/T and `??` count now. The two pie-js trees stopped being described as holding 538 and 375
  changes and are correctly reported as holding 2 and 6.
- `.worktree-gc-a-tree-newer-than-its-roster.py` - a roster is refreshed every 5 minutes, the gc runs
  hourly, and `rig-autodispatch` opens a room every 20. Observed live: the roster named one room at
  23:54 and two at 00:00, `4bb5600b` having appeared in between. A tree whose mtime is newer than the
  roster's `asof` is now left for the next pass, which closes the only way this gc could have deleted
  a live room's tree.
- `.worktree-gc-a-dry-run-writes-nothing.py` - the dry run wrote `$ROOT/.kept-trees`, which
  `sk-worktree-rooms` reads and sends, so a run that changed nothing messaged the owner at 23:59:54
  naming a tree the real pass deleted at 00:01. A dry run may print; it may not leave state behind.

**Removed - 7 directories**, exactly the manifest below: `2151c8b0/kontrl` (0 files),
`94243826/vicus` (byte-identical to master), the four `hookguard-probe` trees (`.git` with 0 commits,
no files), and the `27193055` key directory (only a `libs` symlink). 16 entries down to 9, ~30 MB.

**Kept - 8 trees**, plus `902c23b8`, the live room, which the sweep never considers. The key-derived
branch lookup proved itself here: `93547f2e` is now correctly reported against its own
`task/...-93547f2e` rather than the `...-5ff61f5c` its borrowed pointer had been claiming.

**The report reached the owner**: `told Telegram` at 00:01:50, and the de-duplication then correctly
suppressed the repeat at 00:02:13.

The remaining ~1.0 GB is almost entirely per-room `node_modules` copies and Playwright `test-results`
inside trees that hold work - it is now *reported* rather than silently accumulating, which is the
thing that was actually broken.

## What is already done

- `rig/.worktree-gc-can-finish.py` - the idempotent patch for `/usr/local/bin/sk-worktree`. Proven against a
  copy of the live file: all six replacements land, `bash -n` accepts the result, a second run reports
  "already in - nothing to do", and `usage` still prints.
- `devtools-stacks/host-scripts/sk-worktree-rooms` (+ `.service`, `.timer`) - **installed and running on
  192.168.1.232**, md5-identical to the repo copies. It writes `<trees>/.live-rooms` every five minutes and
  reads `<trees>/.kept-trees` back, sending it through the same panel-settings → Telegram/ntfy path
  `rig-overseer` and `model-watch-notify` use. Verified live: the canvas read returns the one room, the
  roster and the report render, and with the trees root unreachable it writes nothing and exits 1 - which is
  the behaviour that matters, because a missing roster must never read as "every room is gone".

## What is left

VM 105 went down mid-session and nothing this rig holds can start it (see the `depends_on` task). When it is
back:

1. `scp rig/.worktree-gc-can-finish.py root@192.168.1.247:/tmp/ && python3 /tmp/.worktree-gc-can-finish.py`
2. `systemctl start sk-worktree-rooms.service` on 192.168.1.232 so a fresh roster exists.
3. `sk-worktree gc --dry-run`, and read it against the manifest below before letting it run for real.
4. `sk-worktree gc`.
5. Re-mirror `/usr/local/bin/sk-worktree` into `devtools-stacks/app-host-scripts/sk-worktree` and commit -
   the mirror is deliberately **left unpatched** until the host carries the change, so md5 parity stays true.

## The deletion manifest

Every tree below was measured with `git status --porcelain` against its own branch through a throwaway index,
and its branch with `rev-list --count <default>..<branch>`. Nothing was deleted this session.

### Remove - 9 directories, ~104 MB

| key | project | why |
|---|---|---|
| `94243826` | vicus | **byte-identical to `master`**: 0 differences against it through a read-tree'd index. No branch anywhere carries this key. 29 MB. |
| `2151c8b0` | kontrl | **empty**: `find -type f` returns nothing; it holds three directories and the `node_modules`/`vendor` links. No branch carries the key. |
| `62b9d3f3` | hookguard-probe | not a project of this rig; `.git` directory with **0 commits** and no file at all. |
| `7a12e0da` | hookguard-probe | as above. This is the session id in the hook-guard task's own dumped payload. |
| `7d1ba000` | hookguard-probe | as above. |
| `b428503c` | hookguard-probe | as above. |
| `27193055` | (key dir) | holds no tree, only a `libs -> /workspace/libs` scaffolding symlink, which is why `rmdir` has never been able to take it. |

### Keep and report - 6 trees

| key | project | branch | what it holds |
|---|---|---|---|
| `902c23b8` | pie-js | `task/components-pie-js-pie-js-15-...-902c23b8` | **the one live conversation.** Not a candidate at all. |
| `ec726fc7` | vicus | `task/vicus-vicus-settings-59-...-ec726fc7` | 2 modified files **and 2 unmerged commits** (`00128dc`, `5799bd1`). |
| `93547f2e` | vicus | `task/vicus-vicus-e2e-60-...-93547f2e` | 7 uncommitted, including an untracked task document and three Playwright result directories. 544 MB - the largest tree on the disk. |
| `bf532be6` | vicus | `openhands/bf532be6-...` | 4 uncommitted, including an untracked `StepsList.vue` and a modified `Edit.vue`. Its pointer is broken; only the key-derived branch finds it. |
| `3c5e6555` | vicus | `openhands/3c5e6555-...` | 3 uncommitted, including an untracked `vicus-billing-58-...md` and a modified `TariffExpiryCheck.php`. Pointer broken. |
| `bd4c78f5` | php-foundation | `task/spohad-pro-php-foundation-bd4c78f5` | 1 untracked `PROJECT-BRIEF.md`. Registered and clean otherwise; kept only because of that file. |
| `5ff61f5c` | vicus | `task/vicus-vicus-e2e-60-...-5ff61f5c` | 1 untracked task document. |

### Undecided - 2 trees, 77 MB, left for the owner

`01638acd` (pie-js, 29 files) and `3931ac24` (pie-js, 201 files) are **partial** checkouts - most of `main`'s
files are simply absent, so a naive diff calls them 538 and 375 "changes" of which nearly all are deletions.
No branch anywhere carries either key. What they genuinely hold is small: `01638acd` has a modified
`docs/TASKS/pie-js-14-the-layer-model-question.md` and `PROJECT-MAP.md`; `3931ac24` has a modified
`.gitignore`, `PROJECT-MAP.md` and `docs/TASKS/pie-js-02-refactor-to-modern-library.md`.

The patched gc keeps both, because its rule is "any uncommitted change means keep and report", and that is
the right default. Whether they are stale fragments or real work is decided by one question that was being
measured when the host died: does each file's blob already exist somewhere in the project's history? The
check is `git -C components/pie-js log --all --find-object=$(git hash-object <file>)` - and **that walk is
what took VM 105 down**, so it must be run with a memory limit or with `--since`, not bare.
