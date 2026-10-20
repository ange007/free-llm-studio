---
id: rig-apphost-2026-09-23-a-room-trees-broken-node-modules-hides-the-shared-one-and-its-suite-cannot-start
project: free-llm
source: measurement
severity: major
status: done
closed: 2026-09-24
evidence:
  - "Measured 2026-09-23 20:15-20:19 on VM 105: `sk-run npm pie-js test --in=0c6429f5` and `--in=00fee4fc`
    -> `> vitest run`, then `---EXIT:216---` and nothing else, in 1 s. The same call for f7d54b0f and
    902c23b8 ran the suite (443 tests)."
  - "In 0c6429f5's tree `node_modules/.bin/vitest -> ../vitest/vitest.mjs` and there is no
    `node_modules/vitest` at all (`Cannot find module '/components/pie-js/node_modules/vitest/vitest.mjs'`
    when node is pointed at it); its `node_modules/@pie-js/*` are absolute links into
    /workspace/.worktrees/14d01450-.../ (see rig-host-2026-09-23-pie-js-workspace-links-point-into-a-deleted-room-tree)."
  - "sk-run tool_run keeps a tree's own node_modules whenever it is non-empty and only otherwise borrows
    the shared `nodedeps_pie-js` volume read-only - so a half-present node_modules shadows a working one.
    The gate now reports this room as `npm test вийшов з кодом 216 і не надрукував підсумку тестів - набір
    не запустився (виводу немає)`: honest, but the room can never be measured."
acceptance: "A room tree whose node_modules lacks the package's test runner is run against the shared
  dependency volume (or is told precisely which module is missing), and `sk-run npm pie-js test
  --in=0c6429f5` prints a vitest summary."
generated_by: measurement
proposed_on: 2026-09-23
---

# A room tree's broken node_modules hides the shared one, and its suite cannot start

Found while proving the component gate on the two pie-js-15 rooms. Not fixed: the rule "a tree's own
node_modules is the room's own" is deliberate (sk-run tool_run), and changing what counts as usable is a
decision about that rule.

## Closed 2026-09-24 - `rig/.a-component-gate-can-go-green.py` and `-deps.py`

By 2026-09-24 the two trees had a different problem: sk-worktree's link_deps had given them
`node_modules -> ../../../components/pie-js/node_modules`, and tool_run mounts a tree at
/components/pie-js, where that link names itself (`Too many levels of symbolic links`, still
`---EXIT:216---` in 1 s; docker refuses to mount anything over the link). Three other trees had their
own half-installed node_modules with `vitest` present: af4b7d15 (no `fabric`, an interrupted reify in
packages/core/node_modules) died of `Bus error`, 0b043ca4 (fabric without its `dist/index.min.mjs`) failed
to collect 35 of 37 files. And the read-only borrow of the shared volume itself died at startup: `EROFS`
on node_modules/.vite/_svelte_metadata.json.

The rule "a tree's own node_modules is the room's own" is kept for a tree whose install is whole. Now:

* a tree whose node_modules is the rig's link is mounted where the link resolves - /.worktrees/<key>/<leaf>,
  the Domains layout the host and the canvas see - with the shared volume read-only at the canonical
  node_modules; a link to anything else is refused with what it names; `install --in` through the link is
  refused (that write is what rewrote the canonical @pie-js links).
* a tree whose own node_modules lacks the npm script's runner, or has a declared dependency missing or
  without its entry file while the shared volume has it whole, runs on the shared volume, says so on a
  `NOTE:` line naming them, and its workspace packages' own node_modules are masked by the canonical
  checkout's (empty tmpfs on pie-js).
* every read-only borrow gets a tmpfs over node_modules/.vite.

Measured through the live sk-run (md5 f4ae3fc5b7270d19eb1ad425fa05cc88), `npm pie-js test --in=<key>`:
0c6429f5 443/443 `---EXIT:0---`, 00fee4fc 443/443, f7d54b0f 443/443 (own install, untouched), 0b043ca4
443/443 (NOTE, volume), af4b7d15 `Test Files 1 failed | 37 passed (38)` - its own new round-trip test,
902c23b8 `Tests 4 failed | 439 passed` - the four wrapper tests over its own overlays.ts change. Every
tree prints a vitest summary; the two reds are the rooms' code, not the runner.
