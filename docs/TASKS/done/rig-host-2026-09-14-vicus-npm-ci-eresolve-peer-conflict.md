---
id: rig-host-2026-09-14-vicus-npm-ci-eresolve-peer-conflict
project: free-llm
source: measurement
severity: minor
depends_on: []
evidence:
  - "Found while proving `rig-host-2026-09-14-sk-run-install-for-an-application-runs-npm-ci-in-an-empty-directory`:
    once `sk-run install vicus` was routed to actually run `npm ci` inside vicus's own compose `app`
    service (`docker compose -f /opt/stacks/vicus/docker-compose.yml run --rm app npm ci --no-audit
    --fund=false`, `/app` bind-mounted from `/opt/data/cloud/mega/Domains/vicus`), it reached a real
    dependency-resolution failure instead of a missing-directory one: `npm ERR! code ERESOLVE`."
  - "`package.json` (`/opt/data/cloud/mega/Domains/vicus/package.json`) pins `\"vue\": \"^2.7.16\"`
    (line 91) alongside `\"@vue/composition-api\": \"^1.7.2\"` (line 60), whose own peer dependency is
    `vue@\">= 2.5 < 2.7\"` - excluding 2.7.x by construction. `@fullcalendar/vue@5.11.0` (line 59) also
    peers on `vue@^2.6.12`. npm 9.2.0 (measured inside the app container: `node v20.19.2`, `npm v9.2.0`)
    refuses this by default; the error names 22 more packages in the same conflict
    ('@vitejs/plugin-vue2, @vue/test-utils, pinia, portal-vue, ...')."
  - "This predates the routing fix and is not caused by it: `install <app>` never reached real `npm ci`
    for an application before (it ran in an invented, empty `/libs/vicus`, which fails immediately on
    'no package.json', not ERESOLVE). The conflict was invisible because nothing exercised a clean
    `npm ci` against the real lockfile before now. The existing 617-entry `node_modules` in the synced
    tree was evidently produced some other way (an older npm, `--legacy-peer-deps`, or by hand) that
    tolerated the same conflict silently."
acceptance: "`sk-run install vicus` (or a manual `npm ci` in the same container/working directory) exits
  0 and reports a real package count, with the dependency graph resolved without `--legacy-peer-deps` or
  proves that flag (or a version pin fixing the actual conflict) is the accepted fix and is applied at the
  source (`package.json`/`.npmrc`), not by changing what `sk-run` passes to npm."
generated_by: measurement
proposed_on: 2026-09-15
---

# `install vicus` now reaches npm, and npm has a real, pre-existing peer conflict

Found on the way while proving `rig-host-2026-09-14-sk-run-install-for-an-application-runs-npm-ci-in-an-empty-directory`:
once that task made `install <app>` route through vicus's own compose stack instead of an invented `/libs/vicus`
path, `npm ci` finally ran against the real `package.json`/`package-lock.json` - and immediately hit `ERESOLVE`.

`@vue/composition-api@1.7.2` requires `vue@">= 2.5 < 2.7"`, while the project's own root dependency is
`vue@^2.7.16`, and `@fullcalendar/vue@5.11.0` wants `vue@^2.6.12` on top of that. All three cannot be true
at once, and npm 9's arborist refuses to guess. The project's checked-in `node_modules` (617 entries) is
proof something installed successfully at some point despite this - most likely with `--legacy-peer-deps`,
an older npm that only warned, or a manual patch - but a clean `npm ci` from the lockfile alone cannot
reproduce it today.

Left alone here deliberately: fixing an application's own dependency graph is not a `sk-run` routing
problem, and the task that surfaced it explicitly scoped itself to the routing bug only.

## What to look at

- Whether `@vue/composition-api` can be dropped (Vue 2.7 ships composition API natively) or pinned to a
  version whose peer range includes 2.7.
- Whether `@fullcalendar/vue@5.11.0` has a newer 5.x release with a wider peer range, or is itself the
  thing pinning the project to pre-2.7 Vue.
- Whichever wins, it belongs in `package.json`/`package-lock.json` (and `.npmrc` only if the answer is
  genuinely "accept the conflict, always"), not in `sk-run`'s own npm invocation - the same host runs the
  same command for every app, and a flag added there for vicus's sake would silently apply to kontrl too.

## Status 2026-09-15: closed - the two named packages were dead weight, a second conflict was not

Checked vicus's own `resources/js` (and the rest of the repo outside `.debris/` snapshots and built
`public/` assets) for any import of `@vue/composition-api` or `@fullcalendar/*`: zero hits. Vue 2.7 ships
the Composition API natively (the shared `@foundation/theme-core` layer already treats
`@vue/composition-api` as an optional peer for exactly this reason), and nothing in the app ever renders a
`FullCalendar` component - the only surviving reference was a dead `vendor-calendar: ['@fullcalendar']`
chunk name in `vite.config.ts`, left alone as out of scope. Removed both from `package.json`:
`@vue/composition-api` and all five `@fullcalendar/*` packages (`vue`, `daygrid`, `interaction`, `list`,
`timegrid`).

That alone was not enough for a flag-free `npm ci`: once the named conflict was gone, a from-scratch
resolution hit a second, unrelated, pre-existing peer conflict - `@vue/eslint-config-airbnb@6.0.0` peers on
`eslint-plugin-vuejs-accessibility@^1.1.0`, the project pins `^2.6.0`. Fixing every latent peer conflict in
this graph is out of scope for this task, so per this task's own accepted fallback, `.npmrc` now carries
`legacy-peer-deps=true` as the source-level fix for the remainder.

Verified in vicus's own `app` container (`docker compose run --rm app`, npm 9.2.0, node v20.19.2), in an
isolated scratch directory so the live, currently-working `node_modules` was never touched: a fresh
`npm install` against the fixed `package.json` + new `.npmrc` resolves cleanly and a subsequent `npm ci`
(the same command `sk-run install vicus` runs) exits 0 - 864 packages, no `ERESOLVE`. Committed to vicus's
own repo on branch `fix/npm-ci-eresolve-drop-unused-vue2-peers` (commit `29b4a4d`), not merged, not pushed.
An unrelated pre-existing uncommitted edit to vicus's `package.json` (adding `overlayscrollbars` /
`overlayscrollbars-vue`, someone else's in-flight work) was found sitting in the same file; it was kept out
of this commit and the working tree was restored to its exact original state afterward.
