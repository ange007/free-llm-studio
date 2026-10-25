---
id: rig-host-2026-09-23-pie-js-workspace-links-point-into-a-deleted-room-tree
project: free-llm-studio
source: measurement
severity: major
evidence:
  - "Measured 2026-09-23 on VM 105: every entry of
    /opt/data/cloud/mega/Domains/components/pie-js/node_modules/@pie-js/ (angular, core, element,
    playground, plugin-*) is an ABSOLUTE symlink into
    /workspace/.worktrees/14d01450-fade-4d18-b7ff-2db9c0517c15/pie-js/packages/..., dated Sep 13 13:34.
    That tree no longer exists; on the host `/workspace` does not exist at all."
  - "Consequence, reproduced: building packages/element from a clean `git archive` of bef9d95 or future
    with that node_modules mounted fails in tsc with `Cannot find module '@pie-js/core'`
    (pie-editor/export.ts, layers.ts, overlays.ts). With the links replaced by /w/packages/<name> in a
    read-only overlay, both build, and bef9d95's build reproduces examples/pie-element.js byte for byte."
  - "Mechanism (inferred, not proven): sk-worktree's link_deps() gives every tree a relative symlink to
    the canonical node_modules, so an `npm install` run inside a room tree rewrites the CANONICAL
    workspace links to point at that room's own packages - with the canonical path that room saw."
acceptance: "The canonical pie-js node_modules/@pie-js links resolve to the canonical packages (relative
  links), `npm run build` in packages/element succeeds in the canonical checkout and in a fresh room tree,
  and a room's `npm install` can no longer rewrite the canonical links (proven by running one in a tree and
  re-reading the links)."
generated_by: measurement
proposed_on: 2026-09-23
priority: P2
estimate_h: 1
triage: "apphost: all 12 `node_modules/@pie-js` links now relative (`../../packages/..`); file says the third acceptance point was only half met: unverified (2026-10-13)"
---

# pie-js's workspace links point into a room tree that was deleted ten days ago

Found while proving what regenerating the demo bundles would change. Not fixed: the links live in the
MEGA-synced project tree, which only the owner or a room may write.

## Progress 2026-09-24 - `rig/.a-component-gate-can-go-green.py`

Two of the three acceptance points are met; the third is only half met, so the task stays open.

* **The links are relative again**, written by npm and not by hand. The new `sk-run install <component>
  tree` runs `npm install --no-audit --fund=false` in the canonical checkout's own node_modules, in the
  component's toolchain, as the directory's owner (10001), and fails (restoring the lock) if
  package-lock.json comes out different. Rehearsed on a copy first, then run for real: `changed 12
  packages`, `---EXIT:0---`; a `find` of node_modules before and after differs in exactly the twelve
  `@pie-js/*` entries, now `../../packages/<name>`; package-lock.json a6e88c14... and package.json
  76b9bd16... unchanged; `git status` of the checkout unchanged.
* **packages/element builds**: from a clean `git archive future` (4994da4) with the canonical
  node_modules mounted read-only, in rig-node22, `npm run build` exits 0 (dist/pie-element.js 160.65 kB)
  and `vitest run packages/element` passes 3 files / 29 tests. In a fresh room-shaped tree laid out as the
  canvas sees it (/workspace/.worktrees/<id>/pie-js with the rig's link node_modules), the same build
  exits 0; `@pie-js/core` resolves to /workspace/components/pie-js/packages/core.
* **A room's install can no longer rewrite the canonical links - through sk-run only.** `sk-run install
  pie-js --in=<key>` on a tree whose node_modules is the rig's link is now refused with the reason. An
  `npm install` a room's agent runs *inside the canvas* in such a tree still writes through the link into
  the canonical node_modules (/workspace is read-write there); nothing here stops that. What would: the
  canvas mounting the canonical node_modules read-only, or link_deps not linking a tree whose room may
  install. Not decided here.
