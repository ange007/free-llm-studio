---
severity: moderate
priority: P1
estimate_h: 5
triage: "Still open: app_deps_guard node (sk-run-deps.sh:14-21, after the d1eed453 (archive: «sk-run: split into a 34 KB gate plus seven sk-run-∗.sh helpers (slice…») split) denies a changed lock; no SK_NODE_MODULES overlay, no keyed node_modules install or cache for applications (2026-10-18)"
---

# An application tree that changes package-lock.json cannot run its node verbs

Filed 2026-10-11 with the keyed PHP install (stages A and B of docs/research/2026-10-11-every-project-can-test-from-a-room-tree.md).

## Evidence

kontrl and vicus mount the canonical `node_modules` read-only through `docker-compose.worktree.yml`. `sk-run npm|unit|e2e <app> --in=<key>` now
refuses a tree whose `package-lock.json` hash differs from the canonical checkout's (`app_deps_guard node`), because testing it against the
canonical packages measures the wrong code. `install <app> --in=<key>` installs the composer packages only. So a branch that changes
`package-lock.json` has no way to run its vitest/e2e from a room.

## Why not done with the PHP change

`npm ci` into a directory that is a mount point fails (EBUSY on removing `node_modules`), so the composer recipe (mount a temp directory at
`/app/vendor`) does not carry over. The likely shape is `npm ci` in a scratch copy of the manifests (package.json, package-lock.json, workspace
package.jsons), then publish that `node_modules` under `/var/lib/rig-cache/node_modules/<lock sha>` with `slotenv deps commit node_modules`
(the same store proj-test and component `install --in` already use) and mount it through an `SK_NODE_MODULES` overlay variable like `SK_VENDOR`.

## Acceptance

- `sk-run install kontrl --in=<key>` on a tree whose lock differs installs and caches node_modules; `sk-run unit kontrl <spec> --in=<key>` then runs
  against it; a second install on the same lock is a cache hit.
- A tree whose lock equals the canonical one is not slowed (one hash).
- The cache stays under `SLOTENV_DEP_CACHE_GB`; kontrl's node_modules is 819 MB, so measure what two applications and a component leave of the 3 GB.

## Audit 2026-10-26 (REAL)

Still open 2026-10-26: sk-run-deps.sh:16-20 still denies a changed package-lock.json ("no keyed copy for an application"); the 2026-10-25 slotenv commits (2ef87f96) touch only the slot node_modules cache, not an application install with `--in=<key>`.
