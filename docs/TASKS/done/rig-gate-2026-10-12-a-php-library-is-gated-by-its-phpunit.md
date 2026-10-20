---
id: rig-gate-2026-10-12-a-php-library-is-gated-by-its-phpunit
project: free-llm
source: measurement
severity: major
status: done
resolved_on: 2026-10-12
outcome: "component_gate_run picks the runner from the project's manifests (npm test script, composer test script or phpunit.xml, both when both); the syntax fallback is for a project with no suite at all"
evidence:
  - "room 6fa7fc88 (pf-04, libs/php-foundation): merge_ok true, merge_why `синтаксис чистий (немає ні test, ні build-скрипту) - лише синтаксис (проект без тестового набору)`; the project has phpunit.xml and composer `scripts.test`, and `sk-run phpunit php-foundation` on the branch answered `OK (186 tests)`."
---

# Cause

`rigcore/gate/tests.py` `component_gate_run` knew one runner, `npm test` (serverkit `run_npm_script`). A composer project
answered "Missing script", which that code reads as "a project with no suite at all", and it measured the branch with
`component_gate_fallback` (build, else `php -l`). A library with 186 tests merged on a syntax check.

# Change

- `project_runners(project, branch)` reads `package.json`, `composer.json`, `phpunit.xml(.dist)` from the branch
  (`git show <branch>:<file>`) and says `{npm, php}`: npm when package.json has a `test` script, php when composer.json has a
  `test` script or a phpunit config exists. Unreadable manifests give None and keep the old npm-first path.
- `_php_suite` runs serverkit `run_phpunit` (sk-run `phpunit <leaf> --in=<key>`, which installs a lock-ignoring library
  itself). Green needs exit 0 AND a reported test; a run that reported none is not measured, never green.
- A project with both suites runs both; any red is red. A red phpunit leaves nothing for the base comparison to forgive
  (phpunit prints no per-test identities).
- `component_gate_fallback` only when the project has no suite at all. No project names anywhere.
- tests/test_gate_runner_by_manifest_and_a_broken_base.py.
