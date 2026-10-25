---
id: rig-host-2026-10-23-the-stale-node-modules-of-libs-foundation-are-vue-2-and-a-safe-one-off-cleanup
project: free-llm-studio
source: measurement
severity: moderate
estimate_h: 2
depends_on: []
files: docs/OPERATOR.md
evidence:
  - "Measured 2026-10-23 on VM 105 (read-only): /opt/data/cloud/mega/Domains/libs/@foundation/node_modules is 153 MB, written 2026-09-09 (directory mtime 2026-10-05), and its vue is 2.7.16; the package.json beside it (changed 2026-10-22 14:10) asks for vue ^3.5.0."
  - "The docker volume nodedeps__at_foundation (created 2026-09-22, 155 MB) holds the same vue 2.7.16: sk-run mounts it over the package's node_modules for every unit/npm call on @foundation."
  - "Three room trees still link to the canonical directory (rig link, `sk-worktree link_deps`): .worktrees/0c453112-11c1-4bc1-ae11-9e5591aee505/@foundation/node_modules, .worktrees/390b9585-e7e9-4e9c-9c95-e4caaba2b743/@foundation/node_modules and .worktrees/9d3b8a54-0b25-4e38-953c-53a779689026/@foundation/node_modules."
  - "Other canonical trees carry their own node_modules on the same root disk: kontrl 652 MB, vicus 482 MB, pie-js 299 MB, vbb 187 MB (owner's measurement 2026-10-23); .worktrees is 8.4 GB in 165 trees. They are consumed by links and are NOT touched by this task."
  - "docs/research/2026-10-23-app-host-disk.md: the root disk of VM 105 filled twice on 2026-10-23; the node_modules of canonical trees are consumed through links (`sk-worktree link_deps`) so the rig never deletes them by itself."
acceptance: "docs/OPERATOR.md holds a subsection that lists, in order, the checks and commands of the one-off cleanup of libs/@foundation (no tree links to it, remove the canonical node_modules and the nodedeps__at_foundation volume, `sk-run install @foundation`, the unit test that proves vue 3), and `grep -c 'nodedeps__at_foundation' docs/OPERATOR.md` prints at least 1."
generated_by: agent
proposed_on: 2026-10-23
---

# The stale node_modules of libs/@foundation (Vue 2.7) and the safe one-off cleanup

**Why.** libs/@foundation's installed dependencies are from September (vue 2.7.16) while its package.json asks for Vue 3 (evidence 1, 2). A build or a test that resolves `vue` from them runs the wrong major and fails in a way that looks like the room's own bug; they also cost 153 MB in the canonical tree and 155 MB in a volume. The rig must not delete a canonical node_modules by itself, because rooms link to it (evidence 3); this is a task for the operator, done once, with the order below.

## What changes
This task changes only the operator's rule in `docs/OPERATOR.md` (a short subsection, in the style of the neighbouring ones); the cleanup itself is run by the operator by hand, in this order:

1. Find the trees that link to the canonical directory: `find /opt/data/cloud/mega/Domains/.worktrees -maxdepth 3 -lname '*@foundation/node_modules*'`. For each one, say which room it belongs to (`room-projects <key>`); wait until the room is over, or have the room removed. Do not unlink a live room's tree.
2. Make sure nothing runs on the package: no `sk-run` call holds `/var/lock/sk-heavy.lock` (`fuser /var/lock/sk-heavy.lock`) and `docker ps` shows no container with the volume (`docker ps -a --filter volume=nodedeps__at_foundation`).
3. Remove the canonical `libs/@foundation/node_modules` (it is in .gitignore and .megaignore, so neither git nor MEGA carries it) and the volume `docker volume rm nodedeps__at_foundation`.
4. Reinstall: `sk-run install @foundation`. This recreates the volume from `package-lock.json`.
5. Prove it: `sk-run unit @foundation` is green and `docker run --rm -v nodedeps__at_foundation:/n:ro alpine grep '"version"' /n/vue/package.json` prints 3.x.
6. Rebuild the applications that consume @foundation's SOURCES (kontrl, vicus and the demos `foundation`, `kontrl`) only if the test in 5 changed their lock: they use their own node_modules, so normally no rebuild is needed; if `libs/@foundation/package-lock.json` changed since their last build, `sk-run build <app>` for each and check `docker compose ps` shows them up.

## How to verify
`grep -n 'nodedeps__at_foundation' docs/OPERATOR.md` shows the subsection; the operator, after running the six steps, reports the vue version printed by step 5.

## Out of scope
Deleting any other canonical node_modules (kontrl, vicus, pie-js, vbb), automatic cleanup of a canonical tree, and the 8.4 GB of room worktrees (their own GC owns them).
