---
id: rig-apphost-2026-09-22-the-foundation-suite-borrows-kontrl-from-a-path-only-the-canvas-has
project: free-llm-studio
source: measurement
severity: moderate
evidence:
  - "`SSH_ORIGINAL_COMMAND=\"npm @foundation test\" sk-run` on the app host, 2026-09-22 ~21:15 UTC, after
    `install @foundation` filled `nodedeps__at_foundation`: `== base-state` -> `Failed to resolve import
    \"@casl/ability\" from \"acl/ability.ts\"`, the same for `detect-node` and `pinia`; `Test Files 3 failed |
    1 passed (4)`, `---EXIT:1---`."
  - "`libs/@foundation/base-state/vitest.config.*`: `const kontrl = '/workspace/kontrl';` - the peer
    packages are borrowed from the reference application at the canvas container's mount path. The
    container `tool_run` builds mounts only `/components` and `/libs`, so every alias to it is dead there."
acceptance: "`npm @foundation test` through sk-run collects every spec file of the four packages and the
  failures it reports, if any, are the code's own - no `Failed to resolve import` for a peer package."
generated_by: measurement
proposed_on: 2026-09-22
priority: P1
estimate_h: 0.5
triage: "Configs fixed in the libs repo (no /workspace/kontrl; libs/@foundation/package.json declares the peers); no rig test or recorded sk-run proof that all 4 suites collect with no Failed to resolve import - unverified from the repo (2026-10-18)"
status: done
resolved_on: 2026-10-26
---

# The @foundation suite borrows kontrl from a path only the canvas has

Found while proving `rig-apphost-2026-09-22-the-name-check-refuses-four-libraries-before-the-gate-is-asked`:
the name is admitted now and the run happens in a container with its own dependency volume, but the
suite cannot find its peers, because the config names `/workspace/kontrl`.

Options to weigh: the toolchain `package.json` in `libs/@foundation` declares the peers itself (they then
land in `nodedeps__at_foundation`); or `tool_run` mounts the reference application's `node_modules`
read-only at a path the config can find from either place; or the config resolves the reference
application relative to itself with a fallback. The first keeps the library testable on its own, which is
what the toolchain file says it exists for.

## Done (audit 2026-10-26)

Read live on VM 105, 2026-10-26: `SSH_ORIGINAL_COMMAND="npm @foundation test" sk-run` collects all 9 spec files (Test Files 7 failed | 2 passed, 74 tests) and prints no `Failed to resolve import` line; the 50 failures are the code's own (jsdom/SSR/pinia assertions in bootstrap.spec, ssr-import-safety.spec, ApiClient.store.spec, event-listeners.spec, vertical-menu.spec). The vitest configs in libs/@foundation no longer name /workspace/kontrl (only comments about kontrl remain). The failing specs themselves are a libs matter, not this task.
