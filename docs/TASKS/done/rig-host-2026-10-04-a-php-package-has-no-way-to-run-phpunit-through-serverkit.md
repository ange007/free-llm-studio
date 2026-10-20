---
id: rig-host-2026-10-04-a-php-package-has-no-way-to-run-phpunit-through-serverkit
project: free-llm
source: analysis
severity: important
evidence:
  - "devtools-stacks/app-host-scripts/sk-run lines ~976-986: a component (`components/*`, `libs/*`) has no compose stack, so every verb but `npm install init-demo tree-rm validate lint fix` is refused: `DENIED: 'poster-gen' is a component: it has no compose stack, so there is nothing for 'phpunit' to run against`."
  - "rigcore/common/checkplan.py: `vendor/bin/phpunit <file>` is a plausible check for a library (only `php artisan test` and playwright are refused), so a stage whose check is phpunit is accepted by the splitter and the scout, then measured as `unmeasured` (DENIED) forever by the gate: it can never merge."
  - "The scout's stage 0 (\"make the check\", rigcore.scout.make_stage0) for a PHP package with no tests (components/poster-gen, libs/php-foundation tasks) writes phpunit.xml, a tests/Unit test and the check `vendor/bin/phpunit tests/Unit/<Name>Test.php`: nothing on the rig can run it. Also `composer install` has no sk-run verb for a component, only `install` (npm)."
acceptance: "for a component or lib with a composer.json, `sk-run phpunit <project> [filter] [--in=<tree id>]` and `sk-run install <project>` (composer install --no-interaction when there is a composer.json and no package.json, or both) run in the project's own container and the room's own tree; the `run_phpunit` ServerKit tool reaches them; a stage-0 check `vendor/bin/phpunit tests/Unit/XTest.php` on components/poster-gen is measured by the gate (`check_expect: runs`: red with a test report is accepted) instead of `unmeasured`; a test in tests/ proves the DENIED text is gone for a component with composer.json and unchanged for one without."
generated_by: analysis
proposed_on: 2026-10-04
---

# A PHP package has no way to run phpunit through ServerKit

Found while making the scout route "no runnable check" tasks through a stage 0 that makes the check
(rig-bridge-2026-10-04-a-scout-plans-the-task-before-anyone-writes-code). A JS package gets `unit`/`npm` through
`tool_run`; a PHP package under `components/` or `libs/` gets nothing, so a failing test written for it can be
neither run nor proven.

## What to build

- `sk-run`: let `phpunit` (with the existing `--filter` argument) and a composer `install` run for a component through
  `tool_run`, in the toolchain image the project declares (`rig-php-demo:8.3` is the demo image; phpunit needs the CLI
  image plus composer).
- `serverkit-mcp` `run_phpunit` for the `lib` worker profile, and `rigcore.split.CHECK_RUNNERS["lib"]` naming
  `vendor/bin/phpunit <TestFile.php>` once the above exists (today it names only npm and vitest).
- Until then the scout should say so in the stage-0 notice instead of promising a measurable check.

## Closed 2026-10-11 - duplicate of rig-2026-10-11-a-php-library-room-cannot-run-its-tests-in-its-own-tree

The same gap, built and closed under that id: sk-run phpunit <component> [filter] and install for a PHP package (sk-run line 1196 lists 'npm, install, unit, phpunit' for components; commits 0e271966 (archive: «fix: a PHP package's phpunit check is runnable through sk-run, not…»), 67fb6321 (archive: «fix: a PHP package's phpunit check is runnable through sk-run, not…»), 0e6d5a42 (archive: «done: a PHP library room runs its tests in its own tree (sk-run…»)), installed on VM 105 and 109.
