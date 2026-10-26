---
status: open
project: free-llm-studio
area: merge / sk-run (library deps)
filed: 2026-10-13
severity: major
priority: P1
estimate_h: 2
triage: "2026-10-19: PHP done (de0e6dd7 (archive: «fix: a merge that changes a library's manifest refreshes the…»), 6a9eae9e (archive: «fix: refresh-deps is PHP only, keeps the owner's lock, and cannot…»): the merge calls sk-run refresh-deps), and app-vendor-guard (2a23e441 (archive: «app-vendor-guard: drift check, refresh-deps for applications…»), installed 2026-10-18, timer every 5 minutes on VM 105) now repairs composer drift after any commit and tells npm drift once per lock. Open: node libs get a notice only (merge/finish.py:368; kontrl 102 and vicus 198 npm packages differ from their locks, told not refreshed), and the live proof (the next manifest-changing merge into php-foundation, @foundation or pie-js needs no manual install) is awaiting live proof"
---

# A merge that adds a dependency leaves the canonical vendor stale

## Measured (2026-10-13 ~05:00 UTC)

- After pf-04 was merged into php-foundation master (`0f27194`), `sk-run phpunit php-foundation` on the canonical tree failed: `Tests: 186, Errors: 15, Failures: 3`. The errors were `Class "Laravel\Socialite\SocialiteServiceProvider" not found` and `Class "League\OAuth2\Server\Grant\AbstractGrant" not found`.
- The code was fine. The room branch had run `OK (186 tests)` in its own slot, where sk-run resolves a lock-ignored library with `composer update`.
- The canonical tree held an old, ignored `composer.lock` and a `vendor/` installed from it, from before pf-03 added `laravel/socialite` and passport to `composer.json`.
- Nothing refreshes the canonical tree's dependencies after a merge. `sk-run install php-foundation` without `--in` is refused ("a person installs").
- The operator fixed it by hand: `composer update --no-scripts --no-plugins` in the `rig-php83` image. The old lock was saved to `/root/php-foundation-composer.lock.bak-20261013` on 105. After that the run was `OK (186 tests, 535 assertions)`.
- pie-js had the same class of failure earlier: a stale ignored `package-lock.json` made demo builds fail silently for hours.

## Why it matters

The canonical tree is what a person runs, and what the base measurement may read (check `rigcore.onbase` and the gate's base runs). A stale vendor makes a green base look red: every room's run is then judged against a false base red line, and a person sees 18 "failures" that are not real.

## Wanted

- After a merge changes a manifest (`composer.json`, `package.json`) of a project whose lock is not committed, the merge step refreshes that project's canonical dependencies with the same resolver and image sk-run uses for slots. Alternatively, the canonical tree's ignored lock is dropped and the base is always measured in a resolved slot. Pick one, and delete the other path.
- The same applies to node libraries: a stale ignored `package-lock.json`.
- One notice when the refresh fails. No silent red base.

## Acceptance

- A test: a merge that adds a dependency leaves the canonical run green, without a person.
- Live: the next manifest-changing merge into php-foundation, @foundation or pie-js needs no manual install.

## Audit 2026-10-26 (PARTLY)

PHP done (de0e6dd7, 6a9eae9e: merge calls sk-run refresh-deps; app-vendor-guard every 5 minutes on 105). Remains: node libs get a notice only (merge/finish.py:368), and the live proof of one manifest-changing merge into php-foundation, @foundation or pie-js needing no manual install.
