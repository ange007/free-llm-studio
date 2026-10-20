---
severity: major
---

# kontrl: no npm can install from the lockfile, and the SSR container is down

Project: kontrl. Found 2026-10-06 while restoring the kontrl directory after a room renamed it (see the incident in rig-canvas guard work, 2026-10-05 03:35 UTC).

## What is broken
- `kontrl-ssr-1` restart-looped. First it failed with `sh: 1: cross-env: not found`: `node_modules/.bin/cross-env` was missing. After `npm rebuild --ignore-scripts` restored the bin links (the lock was unchanged), it failed with `Error: Cannot find module 'cross-spawn'`: `node_modules` is incomplete, with 832 packages.
- `node_modules` was last changed on 2026-09-30 19:36 UTC. `package-lock.json` was last changed on 2026-09-14 (commits 18c09d4 and 77f148c).
- `npm ci` refuses the lock with npm 9.2 (Debian, the SSR image) and with npm 10.8 (`node:20-bookworm`): `EUSAGE … can only install with an existing package-lock.json`. The verbose log says `loadVirtual TypeError: Cannot read properties of undefined (reading 'extraneous') at loadVirtualLink`. A `file:` link in the lock points at a package entry the lock does not have. `package-lock.json` is `lockfileVersion: 3`, 717 KB.
- `kontrl-ssr-1` is left stopped, so it does not loop. web, app, queue, reverb, scheduler and db run.

## Acceptance
- In a room, or on a branch, `npm install` is run once with the project's own npm config (`legacy-peer-deps=true`). The regenerated `package-lock.json` is reviewed, so that the only changes are the broken `file:` link entries plus whatever install adds. It is committed.
- `npm ci` then succeeds from a clean `node_modules` in the SSR image.
- `kontrl-ssr-1` starts and serves `ssr:serve` with no restart.
- The SSR page renders the builder sections.
- `npm ci` in a clean container is added to kontrl's check, so a lockfile that no npm can install is caught when it is committed, not weeks later.

## Closed 2026-10-13 (triage): belongs to project kontrl

What the project should do: Repair kontrl's package-lock.json so npm can install, and bring the kontrl-ssr container up (live: `kontrl-ssr-1 Restarting (1)`); P1 there.

Evidence: kontrl package-lock.json and SSR container; no free-llm code. Whether it is still down: unverified.
