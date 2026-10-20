---
id: rig-apphost-2026-10-18-no-verb-refreshes-an-applications-vendor-after-a-lock-change
project: free-llm
source: operator-audit
severity: major
priority: P1
estimate_h: 2
depends_on: []
evidence:
  - "2026-10-18, VM 105: kontrl-queue-1 restarted 659 times. kontrl's routes/channels.php required vendor/foundation/backend/routes/channels.php after
    php-foundation was renamed kontrl/foundation -> foundation/backend, but the canonical tree's vendor/ (bind-mounted at /app by every kontrl
    container) was from 2026-08-30 and held only vendor/kontrl/foundation. Nothing reported it; it was found by an agent checking an unrelated merge."
  - "sk-run's install verb refuses to install an application's composer packages in the canonical tree and leaves it to a person. The fix was a hand
    command: `docker compose run --rm --no-deps -T app composer install --no-interaction` in /opt/stacks/kontrl, then `docker compose restart` of the
    six services that mount the tree (sk-run restart would also restart db)."
acceptance: "(1) A rig verb (sk-run) refreshes an application's dependencies in its canonical tree from the committed lock files (composer install,
  npm ci where the stack uses them; never update), in the stack's own image, and restarts only the services that mount the tree. (2) A merge or commit
  that changes composer.lock / package-lock.json of an application, or renames a path package it consumes, runs it or puts a card in the inbox
  saying it is needed. (3) A container restart loop on an application stack (restart count rising over N minutes) becomes an owner notice with the
  last fatal line. (4) Tests for the verb's command shape and the loop detector."
generated_by: operator-audit
proposed_on: 2026-10-18
triage: "Built on branch fix/app-vendor-refresh (2026-10-18), not yet shipped or enabled: (1) `sk-run refresh-deps <app> [--restart] [--composer|--npm]` (sk-run-deps.sh refresh_app_deps); (2) app-vendor-guard + 5-minute timer on 105 repairs composer drift through that verb and tells npm drift once per lock, any commit or sync is covered, not only a rig merge; (3) restart-loop alarm in the same guard (5 restarts in 10 min, critical notice, last fatal line scrubbed, once per incident); (4) tests/test_app_vendor_guard.py. Live read-only check 2026-10-18: vicus has the same fault right now (composer foundation/backend not installed, vicus-queue-1 restart count 698) and 153 npm packages off their lock; kontrl is in step. Open: ship, enable app-vendor-guard.timer, then run `sk-run refresh-deps vicus --restart --composer` (or let the timer) and watch vicus-queue-1."
---

# No verb refreshes an application's vendor after a lock change

A shared library was renamed, the application's lock followed, and the live app crashed in a loop for hours because its vendor/ was never refreshed.
The rig has no verb for it and no alarm for a restart loop.

## Closed 2026-10-19

On `installed` (2a23e441 (archive: «app-vendor-guard: drift check, refresh-deps for applications…»), merge d77beb8d (archive: «Merge branch 'fix/app-vendor-refresh' into ship/avr»), 2026-10-18): `sk-run refresh-deps <app> [--restart] [--composer|--npm]` (sk-run-deps.sh `refresh_app_deps`), `app-vendor-guard` + `app-vendor-guard.timer`
(devtools-stacks/app-host-scripts/), tests/test_app_vendor_guard.py. Live on VM 105, read-only 2026-10-19 12:36 UTC: `app-vendor-guard.timer` is enabled and active (runs every 5 minutes, journal clean);
`app-vendor-guard check` reports kontrl, vicus, foundation and dx12-probe composer-in-step (the only drift left is npm: kontrl 102 and vicus 198 packages, told once per lock and left to a person by design:
`sk-run refresh-deps <app> --npm --restart`); kontrl-queue-1 logged its last `vendor/foundation/backend/routes/channels.php` failure 2026-10-18 18:29 and has been up since 12:31 today, vicus-queue-1 since 12:09 (it had 698 restarts on 10-18). Not exercised live: the
restart-loop alarm (no loop since the guard started).
