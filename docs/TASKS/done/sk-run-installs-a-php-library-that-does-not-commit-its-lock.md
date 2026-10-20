---
id: sk-run-installs-a-php-library-that-does-not-commit-its-lock
project: free-llm
source: measurement
severity: major
status: done
resolved_on: 2026-10-12
outcome: "sk-run install resolves a library from its manifest when its composer.lock is git-ignored; live on op/pf-03: OK (181 tests, 510 assertions)"
evidence:
  - "2026-10-12: `install php-foundation --in=<key>` answered `DENIED: ... has no composer.lock`. php-foundation is a library and git-ignores its lock by convention, so its suite could not run through the sanctioned runner."
---

# What was wrong

`install_php` refused any tree without a composer.lock. A library that does not commit its lock (the owner's
convention) could never be installed by the rig.

# What changed (devtools-stacks/app-host-scripts/sk-run)

- `lib_unlocked`: a tree is a library without a lock when composer.json has `"type": "library"` (or no type and none
  of `artisan`, `bootstrap/app.php`, `public/index.php`) AND `git check-ignore composer.lock` succeeds.
- Only then `install` runs `composer update --prefer-stable --no-interaction --no-scripts --no-plugins` in the tool
  container; the resolved lock lands in the slot's tree (ignored, never committed, never the canonical checkout).
- The vendor cache key is the hash of composer.json + toolchain name + `bucket`, bucket = days since epoch divided by
  `LIB_RESOLVE_MAX_AGE_DAYS` (default 7). `vendor_provider` computes the same key, so the test verbs find the vendor.
- The run prints one `resolved <require|require-dev> <package> <version>` line per top-level requirement (platform
  entries skipped; a package a monorepo replaces is named by its replacer).
- An application without a lock (type project, or an application marker) stays DENIED; a library with a committed
  lock takes the old `composer install` path.
- Node: unchanged. `npm ci` needs a committed lock and nothing here ignores it by convention; a room tree without
  one already falls back to `npm install`.

# Acceptance (met)

- tests/test_a_library_without_a_lock_installs.py (9 tests) plus the keyed-by-lock suite: 24 passed on 109.
- Full suite on 109: 4571 passed, 36 skipped, 0 failed.
- Live on 105 (temp copy of sk-run, throwaway clone of op/pf-03): install then phpunit gave `OK (181 tests, 510 assertions)`.
