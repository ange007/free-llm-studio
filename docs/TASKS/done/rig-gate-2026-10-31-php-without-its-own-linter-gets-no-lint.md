---
id: rig-gate-2026-10-31-php-without-its-own-linter-gets-no-lint
project: free-llm-studio
source: measurement
severity: moderate
evidence:
  - "measured 2026-10-31 over the 28 projects the rooms work in (kontrl, vicus, koopa, ohorona, ohorona-online, piaro*, shariki, tj, auctia, vagonka, omnipay-interkassa, php-foundation, libs/*, components/*): none ships a PHPStan, PHP_CodeSniffer, PHP-CS-Fixer or Laravel Pint config; an ESLint config in 7; a Prettier config in none"
  - "devtools-stacks/app-host-scripts/sk-validate.py:850-905 runs phpstan/phpcs only when find_up finds the project's own config and vendor/bin/phpstan exists; otherwise it adds the NOTE 'phpstan: не налаштовано' and the PHP file is checked by php -l only"
  - "PHPStan level 0 reports unknown classes, functions and methods, wrong argument counts and undefined variables; classes with __callStatic/__get (Laravel facades, Eloquent models) are accepted at level 0, so a Laravel project is quiet enough without Larastan"
  - "devtools-stacks/rig-core/rigcore/gate/validate.py:126 _validate_new_errors_only already compares a branch's TS/Vue errors with the same files on the canonical tree and keeps only new ones; lint_gate_run (validate.py:296) has no such comparison"
acceptance: "tests/test_rig_default_phpstan_2026_10_31.py::test_default_phpstan_runs_only_without_a_project_config (sk-validate's chooser returns the rig default when no phpstan.neon* is found and the project's own config when one is), ::test_raw_output_becomes_warn_lines_tagged_rig and ::test_lint_keeps_only_findings_new_against_the_canonical_tree (lint_gate_run with a stubbed sk_call: a finding present on both the branch and ref='' is dropped, a new one kept) fail before the change and pass after it, and tests/test_changed_files_gate.py stays green."
generated_by: agent
proposed_on: 2026-10-31
check: python3 tests/test_rig_default_phpstan_2026_10_31.py
estimate_h: 5
files: devtools-stacks/app-host-scripts/rig-lint-install, devtools-stacks/app-host-scripts/rig-lint/phpstan-default.neon, devtools-stacks/app-host-scripts/sk-validate.py, devtools-stacks/rig-core/rigcore/gate/validate.py, rig/rig-ship, tests/test_rig_default_phpstan_2026_10_31.py
---

# PHP in a project with no PHPStan config of its own is checked by a rig-owned PHPStan level 0, new errors only

## Why

No project the rooms work in configures a PHP linter (evidence 1), so every PHP change is checked for syntax only (evidence 2). A rig-owned PHPStan at level 0 finds real bugs (evidence 3) with no setup in the project; showing only errors the branch added keeps old code quiet (evidence 4).

## What changes

1. `devtools-stacks/app-host-scripts/rig-lint-install` (new, executable): idempotent sh for the app host (VM 105). Downloads ONE pinned `phpstan.phar` (2.x, from github.com/phpstan/phpstan/releases, sha256 in the script) to `/usr/local/lib/rig-lint/phpstan.phar`; copies `rig-lint/phpstan-default.neon` beside it. Asserts `php /usr/local/lib/rig-lint/phpstan.phar --version` inside the php83 pack image.
2. `devtools-stacks/app-host-scripts/rig-lint/phpstan-default.neon` (new): `parameters: level: 0`, `reportUnmatchedIgnoredErrors: false`, `treatPhpDocTypesAsCertain: false`.
3. `sk-validate.py`, phpstan branch of the phpstan/phpcs loop: when no project config is found, and `vendor/autoload.php` exists, run the rig default instead of skipping: mount `/usr/local/lib/rig-lint` read-only into the same php container (add an optional `extra_mounts` argument to `container()`, appended as `-v host:ctr:ro`), command `php /rig-lint/phpstan.phar analyse -c /rig-lint/phpstan-default.neon --autoload-file=vendor/autoload.php --no-progress --error-format=raw --memory-limit=1G <files>`. Tag each message `phpstan(rig): ...`. No vendor/autoload.php: NOTE `phpstan(rig): немає vendor/autoload.php`. Never in `fix` mode. A project's own config always wins.
4. `devtools-stacks/rig-core/rigcore/gate/validate.py`, `lint_gate_run`: when any finding's text starts with `phpstan(rig):`, call `lint_code` once more with `ref=""` (the canonical tree) on the files that have such findings and drop each `phpstan(rig)` finding whose (path, text) is also there; other checkers' findings are untouched.
5. `rig/rig-ship`: map `rig-lint-install` and `rig-lint/` to the app host next to `sk-validate.py`.
6. `tests/test_rig_default_phpstan_2026_10_31.py` (new): the three tests named in the acceptance; the sk-validate parts call small functions you factor out (the config chooser and the raw-line parser), the gate part stubs `_serverkit.sk_call`.

## How to verify

The test file and tests/test_changed_files_gate.py on CT 109. After shipping, the operator runs rig-lint-install on VM 105 and `sk-run lint koopa <one .php file>`.

## Out of scope

Levels above 0; Larastan or any composer change in a project; phpcs/phpcbf defaults or any formatter (a rig-owned formatter would rewrite whole files); blocking a merge on a lint finding; JS defaults (a separate task).

## Outcome (2026-10-31)

Done, installed 4d8b94ed (705b29ac). The chooser is sk_riglint.phpstan_default; PHPStan 2.3.4's phar and rig-phpstan-default.neon
live in /usr/local/lib/rig-lint (rig-lint-install; rig-ship may now create that directory). Live `sk-run lint kontrl`:
EnforceTariffExpiry.php:134 and :183 "unknown class Log" tagged phpstan(rig), 5-7 s for two files; vicus 40 files 0 findings.
