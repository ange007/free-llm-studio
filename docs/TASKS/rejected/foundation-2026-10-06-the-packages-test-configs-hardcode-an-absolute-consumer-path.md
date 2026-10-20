---
id: foundation-2026-10-06-the-packages-test-configs-hardcode-an-absolute-consumer-path
project: "@foundation"
source: measurement
severity: important
depends_on: []
evidence:
  - "Incident 2026-10-05 03:35:20 UTC: room 4f10b259 (worktree of @foundation/theme-core) ran
    `mv /workspace/kontrl /workspace/kontrl_temp` to learn whether its vitest config worked without kontrl.
    Docker then created an empty `kontrl` directory as the bind-mount source of the restarting kontrl
    containers, MEGAcmd disabled the kontrl sync (\"Mismatch on sync root FSID\") and the stack
    restart-looped (\"Could not open input file: artisan\") for ~37 h unnoticed. The room's question was
    reasonable: the config does depend on that path."
  - "Four configs in libs/@foundation hardcode the same absolute path (grep, 2026-10-06):
    theme-core/vitest.config.ts:11, app-kernel/vitest.config.ts:13, base-state/vitest.config.ts:14,
    app-widgets/vitest.config.ts:14 - each `const kontrl = '/workspace/kontrl';`, then used as
    `path.resolve(kontrl, 'resources/js/themeConfig.js')`, `.../resources/js/src`, and
    `node_modules/<pkg>` for vue, vue-demi, pinia, pinia-plugin-persistedstate, @casl/ability, vue-i18n,
    vue-router, detect-node, lodash."
  - "`/workspace` exists only inside the canvas container (the projects tree mounted read-write). On the
    app host and in sk-run's tool containers the same tree is `/opt/data/cloud/mega/Domains` and only
    `/libs` and `/components` are mounted, so the suite already fails there with `Failed to resolve import
    \"@casl/ability\"` (see rig-apphost-2026-09-22-the-foundation-suite-borrows-kontrl-from-a-path-only-the-canvas-has)."
  - "base-state/vitest.config.ts:11-14 documents the previous breakage of the same line: the relative
    '../../kontrl' became wrong when @foundation moved under `libs/`; it was replaced by the absolute path
    instead of a resolution that survives a move."
acceptance: "No file under libs/@foundation/*/ names an absolute `/workspace/...` or
  `/opt/data/cloud/mega/Domains/...` path (grep returns nothing). Each package's vitest config finds the
  reference application from, in order: the env var `FOUNDATION_REFERENCE_APP` (an absolute directory);
  else a path resolved relative to the config file (`path.resolve(__dirname, '../../../kontrl')` for the
  layout `Domains/libs/@foundation/<pkg>`, checked with fs.existsSync); else a thrown error that names the
  variable and the two paths tried - never a silent alias to a nonexistent directory. With the variable
  pointing at a copy placed in the room's own worktree, `npx vitest run` in each of the four packages
  collects every spec file without touching the shared tree."
generated_by: measurement
proposed_on: 2026-10-06
---

# The packages' test configs hardcode an absolute consumer path

## What is wrong

`libs/@foundation/{theme-core,app-kernel,base-state,app-widgets}/vitest.config.ts` each begin with
`const kontrl = '/workspace/kontrl';`. A shared package must not know where one of its consumers lives in
one particular container. The only way for a room to find out whether the config works without that
path was to move the real directory - which it did, and took the application down for ~37 hours.

## Fix

One small helper shared by the four configs (a `vitest.shared.ts` next to them, or inline in each - the
packages are tested standalone, so a copy per package is acceptable):

```ts
import fs from 'node:fs';
import path from 'node:path';

export function referenceApp(dir: string): string {
    const tried: string[] = [];
    const candidates = [process.env.FOUNDATION_REFERENCE_APP, path.resolve(dir, '../../../kontrl')];
    for (const candidate of candidates) {
        if (!candidate) continue;
        tried.push(candidate);
        if (fs.existsSync(path.join(candidate, 'node_modules'))) return candidate;
    }
    throw new Error(
        `The reference application was not found. Set FOUNDATION_REFERENCE_APP to its directory. Tried: ${tried.join(', ')}`);
}
```

and in each config `const kontrl = referenceApp(__dirname);`. Keep every alias exactly as it is; only
the origin of `kontrl` changes. Do not add `/workspace` or `/opt/data/...` as a third candidate: those are
what this removes.

The longer-term option from the 2026-09-22 task (the packages declare their peers themselves, so no
reference application is needed) is still better; this task is the minimum that makes the current design
safe to test from any tree and from a room's worktree.

## Do not

Edit these files from the free-llm repo: they live in the @foundation project's own repository.

## Closed 2026-10-13 (triage): belongs to project @foundation

What the project should do: Replace the hard-coded consumer path (`const kontrl = '/workspace/kontrl'`, e.g. app-kernel/vitest.config.ts:14) in the four vitest configs of libs/@foundation so the packages' tests do not depend on a path only the canvas has.

Evidence: Four vitest configs in libs/@foundation; `libs/` is not in this repo.
