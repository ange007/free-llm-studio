---
name: serverkit-testing
description: >
  Run project tests and control dev servers through the ServerKit MCP tools.
triggers: ['pest', 'phpunit', 'vitest']
---

## What ServerKit is

A self-hosted app panel that manages the machine where the dev servers run. You reach it only through the
`serverkit` MCP tools — never by ssh, and never by guessing an address. Which applications exist, what they
are called and which domains they serve is not written here: call `list_apps`. Anything this file claimed
about a specific project would be wrong on the next one.

The applications run as docker-compose stacks on that host. Your own container has no access to them: the
code under `/workspace` is a local copy, so `docker` and `php` in your terminal talk to your sandbox, not to
the dev server.

## Bringing a dev server up

These stacks have **no restart policy**, deliberately: a development server must never come back on its own
after someone stops it. The consequence is that they stay down after the docker daemon restarts — a package
upgrade, a reboot — until something starts them.

- `compose_status <app>` — what is actually running. **Only a `-db-` container listed means the application
  itself is down**, which is what a 502 from its domain looks like.
- `compose_up <app>` — start it. Idempotent, safe to call when unsure.
- `start_app <app_id>` — the panel's own call, which also runs compose and reports both halves.
- `wake_app` / `sleep_app` exist but only act on applications the panel manages as `docker` type. For a
  compose-based `php` application they return success without doing anything — if you called one and nothing
  changed, that is why. Use `compose_up`.

A 502 is therefore not evidence of broken code. Check `compose_status` before reading anything into it.

## Running tests

The test tools run inside the application's own container, on the same image and the same mounted code as
the running app, so a pass means it passes on the real runtime:

- `run_tests <app> [filter]` — `php artisan test`, optionally narrowed by `--filter`.
- `run_phpunit <app> [filter]` — when `artisan test` is not what you want.
- `migration_status <app>` — before assuming a migration still needs running; a partially applied migration
  is visible here and reverting code does not undo it.
- `run_npm_script <app> <test|build|lint>` — the JS side.
- `run_e2e <app> [spec]` — Playwright against the real dev server. It starts the stack if idle, which is
  correct here and not a side effect to hide.

**Tests run against the seeded development Postgres, not sqlite.** Both `phpunit.xml` files carry
the sqlite lines **commented out** — measured 04.09.2026 — so a run sees real data: roles (`admin`,
`root`, `user`), tariffs, companies, users. Two consequences, and both have already cost a task:

- **create nothing that the seeder already made.** `Role::create(['name' => 'admin'])` either collides
  on the unique name or quietly creates a second `admin` with a different `guard_name` that no
  middleware ever checks. Use `firstOrCreate` with the guard the app actually uses (`auth:api` → guard
  `api`);
- **wrap your own rows in `DatabaseTransactions`** so they roll back. `RefreshDatabase` would drop the
  seeded data the rest of the suite relies on.

An isolated database does exist — `sk-run --in=<key>` builds a worktree with its own — and that is the
surface for anything that must not see other rows. Ask for it rather than assuming it.

## What not to do

- Do not ask the user to run something on the server that these tools already do.
- Do not conclude a tool «does not exist in this sandbox» because a call failed. Tool names are namespaced
  (`serverkit_run_tests`); if a call returns `Unknown tool`, the connection is fine and the name mapping is
  stale — say so and try once more rather than declaring the integration unavailable.
- Do not add `restart:` policies to a stack's compose file to keep it up. That fights the workflow on
  purpose; if a server keeps disappearing, report it instead.
